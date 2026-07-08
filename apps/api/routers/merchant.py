"""Merchant multilingual content generation router (SPEC-MERCHANT-001).

``POST /api/merchant/generate-content`` orchestrates the full Phase 3
pipeline: Step 1 (offering localization, per language) + Step 2 (SNS drafts)
+ Step 3 (review replies), all run concurrently via
``services.llm_orchestration.generate_merchant_content``.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from models.merchant import MerchantContentRequest, MerchantContentResponse
from services import llm_orchestration
from services.validation import HallucinationError, ResponsePolicyViolationError

router = APIRouter(prefix="/api/merchant", tags=["merchant"])


@router.post("/generate-content", response_model=MerchantContentResponse)
async def generate_content(request: MerchantContentRequest) -> MerchantContentResponse:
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
    """
    try:
        return await llm_orchestration.generate_merchant_content(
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
