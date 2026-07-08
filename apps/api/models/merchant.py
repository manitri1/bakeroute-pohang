"""Merchant multilingual content generation models (SPEC-MERCHANT-001).

``business_type`` reuses ``models.store.Category`` (cafe/bakery/bookstore)
rather than defining a new enum, per plan.md §1.1 ("신규 BusinessType enum을
별도 정의하지 않고 Category를 그대로 재사용"). ``target_languages`` reuses
``models.localize.TargetLanguage`` for the same reason (spec.md header note:
"TargetLanguage는 models/localize.py 기존 enum 재사용(신규 정의 금지)").
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from models.localize import TargetLanguage
from models.store import Category

APPROVAL_STATUS_PENDING_OWNER_REVIEW = "pending_owner_review"


class Offering(BaseModel):
    """A single menu item (cafe/bakery) or curated book (bookstore).

    ``features`` holds ingredient/taste highlights for cafe/bakery, or
    plot-summary/recommendation-reason bullet points for bookstore (spec.md §4.2).
    """

    item: str
    features: list[str] = Field(default_factory=list)


class MerchantProfile(BaseModel):
    """Store-submitted profile driving all three content-generation steps (R1, R2)."""

    store_id: str
    name: str
    business_type: Category
    offerings: list[Offering] = Field(default_factory=list)


class ReviewSentiment(StrEnum):
    """Sentiment label attached to a single recent review."""

    POSITIVE = "positive"
    NEGATIVE = "negative"


class RecentReview(BaseModel):
    """A single recent customer review submitted by the store owner."""

    rating: int = Field(..., ge=1, le=5)
    text: str
    sentiment: ReviewSentiment


class ResponsePolicy(BaseModel):
    """Actions the store owner has actually pre-approved for review replies (R4)."""

    allowed_actions: list[str] = Field(default_factory=list)


class Phase3Status(StrEnum):
    """Top-level status of the Phase 3 merchant content response.

    Intentionally limited to SUCCESS/ERROR (SPEC-MERCHANT-001 R5): a
    "published"/"posted"/"sent" value must never be representable here, since
    approval-gate state transitions (approved/rejected/published) belong to
    SPEC-APPROVAL-GATE-001, not this SPEC.
    """

    SUCCESS = "success"
    ERROR = "error"


class LocalizedOfferingItem(BaseModel):
    """A single offering's translated/localized description in one language."""

    item: str
    description: str


class OfferingLocalization(BaseModel):
    """One language's full set of localized offering descriptions.

    ``status`` mirrors ``models.localize.LocalizedRouteCopy`` so that a
    single language's generation failure is reported per-language without
    aborting the other languages' ``asyncio.gather`` batch (plan.md §1.3
    partial-success policy, same as SPEC-LOCALE-001). On error, ``items`` is
    left empty and the failure reason is not exposed via this model (kept in
    server-side logs only).
    """

    language: TargetLanguage
    items: list[LocalizedOfferingItem] = Field(default_factory=list)
    status: Phase3Status = Phase3Status.SUCCESS


class SnsDraftType(StrEnum):
    """The three SNS draft types generated in Step 2 (refs/bakeroute_phase_03.md §2)."""

    SHORT_PROMO = "short_promo"
    SEASONAL_EVENT = "seasonal_event"
    STORYTELLING = "storytelling"


class SnsDraft(BaseModel):
    """A single SNS post draft (one of the 3 types).

    ``language`` defaults to ``ko`` because Step 2 is a single brand-tone
    driven call (not per-``target_languages``, unlike Step 1) — see
    refs/bakeroute_phase_03.md §3 Output Data example, where every
    ``sns_drafts[].language`` value is ``"ko"``.
    """

    type: SnsDraftType
    language: TargetLanguage = TargetLanguage.KO
    text: str


class ReviewReply(BaseModel):
    """A single review-reply draft, keyed to its source review via ``review_ref``."""

    review_ref: str
    reply: str


class MerchantContentRequest(BaseModel):
    """Client-facing request body for ``POST /api/merchant/generate-content``."""

    merchant_profile: MerchantProfile
    brand_tone: str
    target_languages: list[TargetLanguage] = Field(
        default_factory=lambda: [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA]
    )
    recent_reviews: list[RecentReview] = Field(default_factory=list)
    response_policy: ResponsePolicy = Field(default_factory=ResponsePolicy)


class ApprovalStatus(StrEnum):
    """Approval-gate state machine states (SPEC-APPROVAL-GATE-001 G1/G2).

    ``PENDING_OWNER_REVIEW`` reuses ``APPROVAL_STATUS_PENDING_OWNER_REVIEW``'s
    string value so that ``MerchantContentResponse.approval_status``'s frozen
    ``Literal["pending_owner_review"]`` (SPEC-MERCHANT-001) and this enum
    member always agree on the wire value.
    """

    PENDING_OWNER_REVIEW = APPROVAL_STATUS_PENDING_OWNER_REVIEW
    APPROVED = "approved"
    REJECTED = "rejected"


class MerchantContentResponse(BaseModel):
    """Final response returned by ``POST /api/merchant/generate-content``.

    ``approval_status`` is fixed to the single literal value
    ``"pending_owner_review"`` (R5): this SPEC only ever produces drafts
    awaiting the store owner's review, so the *type itself* excludes any
    other value (e.g. ``approved``/``rejected``, which belong to
    SPEC-APPROVAL-GATE-001's state-transition responsibility -- this SPEC
    only creates the contract field SPEC-APPROVAL-GATE-001 consumes).
    """

    phase_3_status: Phase3Status
    approval_status: Literal["pending_owner_review"] = APPROVAL_STATUS_PENDING_OWNER_REVIEW
    offering_localization: list[OfferingLocalization] = Field(default_factory=list)
    sns_drafts: list[SnsDraft] = Field(default_factory=list)
    review_replies: list[ReviewReply] = Field(default_factory=list)


class MerchantContentRecord(BaseModel):
    """A stored, stateful merchant-content record (SPEC-APPROVAL-GATE-001 G1/G2).

    Unlike ``MerchantContentResponse`` (SPEC-MERCHANT-001's frozen output
    contract -- never modified by this SPEC), this model represents the
    persisted approval-queue entry: a ``content_id``/``store_id`` identity, a
    *mutable* ``approval_status`` (unlike the response's frozen literal), and
    a ``created_at`` timestamp, layered on top of the same content payload
    (``offering_localization``/``sns_drafts``/``review_replies``).

    ``@SPEC:APPROVAL-GATE-001-G1`` -- ``services.merchant_content_store``
    guarantees every record is first persisted with
    ``approval_status=ApprovalStatus.PENDING_OWNER_REVIEW``.
    """

    content_id: str
    store_id: str
    approval_status: ApprovalStatus
    offering_localization: list[OfferingLocalization] = Field(default_factory=list)
    sns_drafts: list[SnsDraft] = Field(default_factory=list)
    review_replies: list[ReviewReply] = Field(default_factory=list)
    created_at: datetime
