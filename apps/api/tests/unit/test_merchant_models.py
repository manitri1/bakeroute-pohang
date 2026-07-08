"""Unit tests for models.merchant (SPEC-MERCHANT-001).

Covers R5's contract requirement (approval_status is a fixed literal, and
Phase3Status can never represent a "published" state) plus basic model
construction/defaults.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from models.localize import TargetLanguage
from models.merchant import (
    APPROVAL_STATUS_PENDING_OWNER_REVIEW,
    MerchantContentRequest,
    MerchantContentResponse,
    MerchantProfile,
    Offering,
    Phase3Status,
    RecentReview,
    ResponsePolicy,
    ReviewSentiment,
    SnsDraftType,
)
from models.store import Category


def make_merchant_profile() -> MerchantProfile:
    return MerchantProfile(
        store_id="STORE_014",
        name="영일대 브레드하우스",
        business_type=Category.BAKERY,
        offerings=[Offering(item="소금빵", features=["매일 아침 직접 반죽", "겉바속촉"])],
    )


class TestMerchantProfileReusesCategoryEnum:
    def test_business_type_field_type_is_category(self):
        assert MerchantProfile.model_fields["business_type"].annotation is Category

    def test_accepts_all_three_business_types(self):
        for business_type in (Category.CAFE, Category.BAKERY, Category.BOOKSTORE):
            profile = MerchantProfile(
                store_id="STORE_X", name="테스트 매장", business_type=business_type, offerings=[]
            )
            assert profile.business_type == business_type


class TestMerchantContentRequestReusesTargetLanguageEnum:
    def test_target_languages_field_type_is_list_of_target_language(self):
        request = MerchantContentRequest(
            merchant_profile=make_merchant_profile(), brand_tone="친근하고 캐주얼한 톤"
        )
        assert request.target_languages == [TargetLanguage.KO, TargetLanguage.EN, TargetLanguage.JA]

    def test_default_response_policy_has_no_allowed_actions(self):
        request = MerchantContentRequest(
            merchant_profile=make_merchant_profile(), brand_tone="친근하고 캐주얼한 톤"
        )
        assert request.response_policy.allowed_actions == []


class TestPhase3StatusExcludesPublishedStates:
    def test_only_success_and_error_values_exist(self):
        assert {status.value for status in Phase3Status} == {"success", "error"}

    def test_published_is_not_a_valid_value(self):
        with pytest.raises(ValueError):
            Phase3Status("published")


class TestMerchantContentResponseApprovalStatus:
    def test_approval_status_defaults_to_pending_owner_review(self):
        response = MerchantContentResponse(phase_3_status=Phase3Status.SUCCESS)
        assert response.approval_status == "pending_owner_review"
        assert response.approval_status == APPROVAL_STATUS_PENDING_OWNER_REVIEW

    def test_approval_status_rejects_any_other_literal_value(self):
        with pytest.raises(ValidationError):
            MerchantContentResponse(phase_3_status=Phase3Status.SUCCESS, approval_status="approved")

    def test_approval_status_field_annotation_is_a_single_literal(self):
        # Regression guard: the field must be typed as Literal["pending_owner_review"],
        # not a broader str/enum that could later admit "approved"/"rejected"/"published".
        import typing

        annotation = MerchantContentResponse.model_fields["approval_status"].annotation
        assert typing.get_origin(annotation) is typing.Literal
        assert typing.get_args(annotation) == ("pending_owner_review",)


class TestRecentReviewSentiment:
    def test_accepts_positive_and_negative(self):
        positive = RecentReview(rating=5, text="좋아요", sentiment=ReviewSentiment.POSITIVE)
        negative = RecentReview(rating=1, text="별로예요", sentiment=ReviewSentiment.NEGATIVE)
        assert positive.sentiment == ReviewSentiment.POSITIVE
        assert negative.sentiment == ReviewSentiment.NEGATIVE

    def test_rejects_rating_outside_one_to_five(self):
        with pytest.raises(ValidationError):
            RecentReview(rating=6, text="좋아요", sentiment=ReviewSentiment.POSITIVE)


class TestSnsDraftType:
    def test_three_documented_types_exist(self):
        assert {t.value for t in SnsDraftType} == {"short_promo", "seasonal_event", "storytelling"}


class TestResponsePolicy:
    def test_default_allowed_actions_is_empty_list(self):
        assert ResponsePolicy().allowed_actions == []
