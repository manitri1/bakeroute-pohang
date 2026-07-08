"""Contract test: SPEC-MERCHANT-001 output shape and cross-SPEC enum reuse.

manager-strategy's approved design decisions asserted here:
  - ``MerchantProfile.business_type`` reuses ``models.store.Category`` (no
    separate ``BusinessType`` enum defined).
  - ``MerchantContentRequest.target_languages`` reuses
    ``models.localize.TargetLanguage`` (no separate enum redefined).
  - ``MerchantContentResponse.approval_status`` is a fixed
    ``Literal["pending_owner_review"]`` -- the contract field
    SPEC-APPROVAL-GATE-001 will consume.
  - ``Phase3Status`` only ever has 2 members (SUCCESS/ERROR); a "published"
    state must not be representable (R5).
"""

from __future__ import annotations

import typing

from models.localize import TargetLanguage
from models.merchant import (
    MerchantContentRequest,
    MerchantContentResponse,
    MerchantProfile,
    Phase3Status,
)
from models.store import Category


class TestBusinessTypeReusesCategoryEnum:
    def test_no_new_business_type_enum_is_defined(self):
        # MerchantProfile.business_type must be typed as models.store.Category
        # directly, not a lookalike enum with the same string values.
        assert MerchantProfile.model_fields["business_type"].annotation is Category

    def test_category_still_has_exactly_the_three_documented_business_types(self):
        assert {c.value for c in Category} == {"cafe", "bakery", "bookstore"}


class TestTargetLanguageReusedFromLocalizeModule:
    def test_merchant_content_request_target_languages_uses_localize_target_language(self):
        annotation = MerchantContentRequest.model_fields["target_languages"].annotation
        assert typing.get_args(annotation)[0] is TargetLanguage


class TestPhase3StatusContract:
    def test_exactly_two_members_success_and_error(self):
        assert {status.value for status in Phase3Status} == {"success", "error"}
        assert len(list(Phase3Status)) == 2


class TestMerchantContentResponseTopLevelSchema:
    def test_top_level_fields_match_spec_output_schema(self):
        expected_fields = {
            "phase_3_status",
            "approval_status",
            "offering_localization",
            "sns_drafts",
            "review_replies",
        }
        assert set(MerchantContentResponse.model_fields.keys()) == expected_fields

    def test_approval_status_default_matches_literal_value(self):
        field = MerchantContentResponse.model_fields["approval_status"]
        assert field.default == "pending_owner_review"
