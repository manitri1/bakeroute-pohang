"""Merchant multilingual content generation + approval-gate router
(SPEC-MERCHANT-001, SPEC-APPROVAL-GATE-001).

``POST /api/merchant/generate-content`` orchestrates the full Phase 3
pipeline: Step 1 (offering localization, per language) + Step 2 (SNS drafts)
+ Step 3 (review replies), all run concurrently via
``services.llm_orchestration.generate_merchant_content``.

SPEC-APPROVAL-GATE-001 additions (G1, G2, G4) live in this same file per
plan.md §2 ("라우터 계층은 SPEC-MERCHANT-001과 파일을 공유하되, 함수/엔드포인트는
명확히 분리"):
  - ``generate_content`` gains registration (G1) + notification (G4) side
    effects; its response body/schema is unchanged (SPEC-MERCHANT-001's
    ``MerchantContentResponse`` contract is frozen).
  - ``POST /api/merchant/content/{content_id}/approve`` and
    ``.../reject`` (G2) are new, separate endpoints.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Response

from models.merchant import (
    MerchantContentRecord,
    MerchantContentRequest,
    MerchantContentResponse,
)
from services import llm_orchestration
from services.approval_gate import InvalidApprovalTransitionError, apply_approval, apply_rejection
from services.merchant_content_store import InMemoryMerchantContentStore, MerchantContentStore
from services.notification import LoggingNotificationSender, NotificationSender
from services.validation import HallucinationError, ResponsePolicyViolationError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/merchant", tags=["merchant"])

# Default singletons used when no dependency override is supplied.
# Production deployments should override these dependencies (e.g. in
# main.py or a startup hook) with a SupabaseMerchantContentStore instance,
# exactly like routers.localize overrides get_route_copy_cache with
# SupabaseRouteCopyCache.
_default_content_store = InMemoryMerchantContentStore()
_default_notification_sender = LoggingNotificationSender()


def get_merchant_content_store() -> MerchantContentStore:
    """FastAPI dependency provider for the merchant content approval-queue
    store. Overridden in tests via ``app.dependency_overrides``."""
    return _default_content_store


def get_notification_sender() -> NotificationSender:
    """FastAPI dependency provider for the owner approval-request
    notification sender. Overridden in tests via ``app.dependency_overrides``."""
    return _default_notification_sender


@router.post("/generate-content", response_model=MerchantContentResponse)
async def generate_content(
    request: MerchantContentRequest,
    response: Response,
    store: MerchantContentStore = Depends(get_merchant_content_store),
    notifier: NotificationSender = Depends(get_notification_sender),
) -> MerchantContentResponse:
    """Generate multilingual offering descriptions, SNS drafts, and review replies.

    Pipeline (SPEC-MERCHANT-001 R1/R2/R3/R4/R5):
    1. Step 1 (per-language offering localization), Step 2 (SNS drafts), and
       Step 3 (review replies) run concurrently
       (``services.llm_orchestration.generate_merchant_content``).
    2. Step 1 allows partial per-language failure (mirrors SPEC-LOCALE-001);
       a failed language is reported via that language's own
       ``status: "error"`` entry, not a request-level failure.
    3. Step 2/Step 3 have no partial-success concept: a hallucination
       (``HallucinationError``, R3) or an out-of-policy commitment
       (``ResponsePolicyViolationError``, R4) detected there aborts the
       whole request with HTTP 502.
    4. ``approval_status: "pending_owner_review"`` is always attached to a
       successful response (R5) -- this endpoint never marks content as
       published/posted/sent.

    SPEC-APPROVAL-GATE-001 additions (side effects only -- the JSON response
    body/schema above is unchanged, per the frozen ``MerchantContentResponse``
    contract):
    5. ``@SPEC:APPROVAL-GATE-001-G1``: the generated content is always
       registered in ``store`` as a brand-new ``pending_owner_review``
       record. The newly assigned ``content_id`` is exposed via the
       ``X-Content-Id`` response header (not the JSON body).
    6. ``@SPEC:APPROVAL-GATE-001-G4``: an approval-request notification is
       sent for the new record. A notification failure is logged and
       swallowed here -- it must never roll back step 5's registration.
    """
    try:
        content = await llm_orchestration.generate_merchant_content(
            merchant_profile=request.merchant_profile,
            brand_tone=request.brand_tone,
            target_languages=request.target_languages,
            recent_reviews=request.recent_reviews,
            response_policy=request.response_policy,
        )
    except (HallucinationError, ResponsePolicyViolationError) as exc:
        raise HTTPException(
            status_code=502, detail=f"merchant content generation validation failed: {exc}"
        ) from exc

    content_id = store.save(content, store_id=request.merchant_profile.store_id)
    response.headers["X-Content-Id"] = content_id

    record = store.get(content_id)
    if record is not None:
        try:
            await notifier.send_approval_request(record)
        except Exception:
            # G4: a notification failure must never undo G1's registration.
            logger.warning(
                "approval-request notification failed for content_id=%s",
                content_id,
                exc_info=True,
            )

    return content


@router.post("/content/{content_id}/approve", response_model=MerchantContentRecord)
async def approve_content(
    content_id: str,
    store: MerchantContentStore = Depends(get_merchant_content_store),
) -> MerchantContentRecord:
    """``@SPEC:APPROVAL-GATE-001-G2`` -- approve pending content.

    Status-code contract (acceptance.md Scenario 2/4, §2):
      - unknown ``content_id`` -> 404.
      - ``pending_owner_review -> approved`` -> 200 (transitioned).
      - ``approved -> approved`` -> 200 (idempotent no-op).
      - ``rejected`` -> 409 (direct ``rejected -> approved`` disallowed).
    """
    record = store.get(content_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"content {content_id} not found")

    try:
        transitioned = apply_approval(record)
    except InvalidApprovalTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    updated = store.update_status(
        content_id, transitioned.approval_status, expected_status=record.approval_status
    )
    if updated is None:
        # Optimistic-concurrency guard tripped: the record changed between
        # this request's get() and update_status() calls.
        raise HTTPException(
            status_code=409, detail=f"content {content_id} was concurrently modified"
        )
    return updated


@router.post("/content/{content_id}/reject", response_model=MerchantContentRecord)
async def reject_content(
    content_id: str,
    store: MerchantContentStore = Depends(get_merchant_content_store),
) -> MerchantContentRecord:
    """``@SPEC:APPROVAL-GATE-001-G2`` -- reject pending content.

    Mirrors ``approve_content``'s status-code contract for the opposite
    transition (``pending_owner_review -> rejected``); ``approved`` content
    cannot be directly rejected (409).
    """
    record = store.get(content_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"content {content_id} not found")

    try:
        transitioned = apply_rejection(record)
    except InvalidApprovalTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    updated = store.update_status(
        content_id, transitioned.approval_status, expected_status=record.approval_status
    )
    if updated is None:
        raise HTTPException(
            status_code=409, detail=f"content {content_id} was concurrently modified"
        )
    return updated
