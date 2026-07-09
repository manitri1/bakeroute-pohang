"""Unit tests for services.validation (SPEC-ROUTE-001 R3, R4)."""

from __future__ import annotations

import pytest

from models.merchant import MerchantProfile, Offering, RecentReview, ResponsePolicy, ReviewSentiment
from models.route import RankedCandidateStore, RecommendedStop, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown, Store
from services.validation import (
    CorridorMismatchError,
    HallucinationError,
    ResponsePolicyViolationError,
    normalize_theme_tags,
    validate_corridor_membership,
    validate_localized_text_no_hallucination,
    validate_merchant_content_no_hallucination,
    validate_no_distorted_eta,
    validate_no_exaggeration_phrases,
    validate_no_hallucination,
    validate_no_unknown_store_mentions,
    validate_reason_grounding,
    validate_response_policy_compliance,
)


def make_ranked_store(store_id: str, **overrides) -> RankedCandidateStore:
    defaults = dict(
        store_id=store_id,
        name=f"Store {store_id}",
        category=Category.BAKERY,
        distance_m=400.0,
        eta_walk_min=6,
        tags=[],
        review_score=4.0,
        lat=36.05,
        lon=129.38,
        closed=False,
        corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
        score_breakdown=ScoreBreakdown(
            proximity=0.9,
            dwell_fit=0.7,
            category_diversity=0.6,
            travel_friction=0.85,
            review_quality=0.3,
        ),
    )
    defaults.update(overrides)
    return RankedCandidateStore(**defaults)


class TestValidateNoHallucination:
    def test_passes_when_all_reason_store_ids_are_in_candidates(self):
        candidates = [make_ranked_store("STORE_014"), make_ranked_store("STORE_022")]
        reasons = {"STORE_014": "reason a", "STORE_022": "reason b"}

        validate_no_hallucination(reasons, candidates)  # should not raise

    def test_raises_when_reason_references_unknown_store_id(self):
        candidates = [make_ranked_store("STORE_014"), make_ranked_store("STORE_022")]
        reasons = {"STORE_014": "reason a", "STORE_999": "hallucinated reason"}

        with pytest.raises(HallucinationError, match="STORE_999"):
            validate_no_hallucination(reasons, candidates)

    def test_empty_reasons_and_empty_candidates_passes(self):
        validate_no_hallucination({}, [])  # should not raise


class TestValidateNoUnknownStoreMentions:
    def test_passes_when_only_known_store_ids_mentioned(self):
        candidates = [make_ranked_store("STORE_014")]
        text = "STORE_014는 도보 6분 거리에 있습니다."

        validate_no_unknown_store_mentions(text, candidates)  # should not raise

    def test_raises_when_unknown_store_id_token_present(self):
        candidates = [make_ranked_store("STORE_014")]
        text = "STORE_014와 함께 STORE_999도 방문하세요."

        with pytest.raises(HallucinationError, match="STORE_999"):
            validate_no_unknown_store_mentions(text, candidates)

    def test_raises_when_known_other_store_name_present(self):
        candidates = [make_ranked_store("STORE_014")]
        text = "이 동선에는 죽도시장 유명맛집도 포함됩니다."

        with pytest.raises(HallucinationError, match="죽도시장 유명맛집"):
            validate_no_unknown_store_mentions(
                text, candidates, known_other_store_names=["죽도시장 유명맛집"]
            )


class TestValidateCorridorMembership:
    def test_passes_when_store_belongs_to_corridor(self):
        store = Store(
            store_id="STORE_014",
            name="Store",
            category=Category.BAKERY,
            distance_m=400.0,
            eta_walk_min=6,
            tags=[],
            review_score=4.0,
            lat=36.05,
            lon=129.38,
            closed=False,
            corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
        )

        validate_corridor_membership(store, Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE)

    def test_raises_when_store_does_not_belong_to_corridor(self):
        store = Store(
            store_id="STORE_014",
            name="Store",
            category=Category.BAKERY,
            distance_m=400.0,
            eta_walk_min=6,
            tags=[],
            review_score=4.0,
            lat=36.05,
            lon=129.38,
            closed=False,
            corridor_ids=[Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
        )

        with pytest.raises(CorridorMismatchError, match="STORE_014"):
            validate_corridor_membership(store, Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE)

    def test_raises_when_store_has_no_corridors_at_all(self):
        store = Store(
            store_id="STORE_ORPHAN",
            name="Orphan Store",
            category=Category.CAFE,
            distance_m=400.0,
            eta_walk_min=6,
            tags=[],
            review_score=4.0,
            lat=36.05,
            lon=129.38,
            closed=False,
            corridor_ids=[],
        )

        with pytest.raises(CorridorMismatchError):
            validate_corridor_membership(store, Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE)


class TestValidateReasonGrounding:
    def test_clean_when_reason_only_mentions_high_contributing_factor(self):
        breakdown = {
            "proximity": 0.9,
            "dwell_fit": 0.7,
            "category_diversity": 0.6,
            "travel_friction": 0.85,
            "review_quality": 0.3,
        }
        reason = "도보로 가까운 거리에 있어 이동이 편리합니다."

        report = validate_reason_grounding(reason, breakdown, store_id="STORE_014")

        assert report.is_clean

    def test_flags_when_reason_cites_low_contributing_review_quality(self):
        breakdown = {
            "proximity": 0.9,
            "dwell_fit": 0.7,
            "category_diversity": 0.6,
            "travel_friction": 0.85,
            "review_quality": 0.3,
        }
        reason = "리뷰가 정말 좋아서 추천합니다."

        report = validate_reason_grounding(reason, breakdown, store_id="STORE_014")

        assert not report.is_clean
        assert any(issue.factor == "review_quality" for issue in report.issues)

    def test_empty_reason_yields_no_issues(self):
        breakdown = {"proximity": 0.1}

        report = validate_reason_grounding("", breakdown)

        assert report.is_clean

    def test_missing_factor_in_breakdown_treated_as_zero_contribution(self):
        reason = "리뷰가 좋아서"

        report = validate_reason_grounding(reason, {})

        assert not report.is_clean


def make_route_json(
    *, origin: str = "스페이스워크", store_id: str = "STORE_014", eta_walk_min: int = 6
) -> RouteDetail:
    return RouteDetail(
        origin=origin,
        recommended_stops=[
            RecommendedStop(
                store_id=store_id,
                name="영일대 브레드하우스",
                eta_walk_min=eta_walk_min,
                reason="도보로 가까운 거리",
                theme_match=["sea view", "local bakery"],
                category=Category.BAKERY,
                review_score=4.6,
                lat=36.05,
                lon=129.38,
            )
        ],
        route_summary="스페이스워크에서 도보로 이동하는 동선입니다.",
    )


class TestValidateNoExaggerationPhrases:
    @pytest.mark.parametrize("phrase", ["최고", "무조건", "100%", "유일"])
    def test_returns_false_when_forbidden_phrase_present(self, phrase: str):
        assert validate_no_exaggeration_phrases(f"이곳은 {phrase}입니다.") is False

    def test_returns_true_when_text_is_clean(self):
        assert validate_no_exaggeration_phrases("바다뷰가 아름다운 곳입니다.") is True

    def test_returns_true_for_empty_text(self):
        assert validate_no_exaggeration_phrases("") is True


class TestNormalizeThemeTags:
    def test_deduplicates_and_trims_without_category(self):
        result = normalize_theme_tags([" sea view ", "sea view", "local bakery", ""])
        assert result == ["sea view", "local bakery"]

    def test_drops_tags_exclusive_to_other_categories_for_bookstore(self):
        tags = ["indie bookstore", "book cafe", "specialty coffee", "sea view"]
        result = normalize_theme_tags(tags, category=Category.BOOKSTORE)
        assert "specialty coffee" not in result
        assert "indie bookstore" in result
        assert "book cafe" in result
        assert "sea view" in result

    def test_drops_tags_exclusive_to_other_categories_for_bakery(self):
        tags = ["local bakery", "indie bookstore", "sea view"]
        result = normalize_theme_tags(tags, category=Category.BAKERY)
        assert "indie bookstore" not in result
        assert "local bakery" in result
        assert "sea view" in result

    def test_never_adds_new_tags(self):
        tags = ["indie bookstore"]
        result = normalize_theme_tags(tags, category=Category.BOOKSTORE)
        assert set(result) <= {"indie bookstore"}


class TestValidateLocalizedTextNoHallucination:
    def test_passes_when_only_known_store_mentioned(self):
        route_json = make_route_json()
        validate_localized_text_no_hallucination("STORE_014는 가깝습니다.", route_json)  # no raise

    def test_raises_when_unknown_store_id_mentioned(self):
        route_json = make_route_json()
        with pytest.raises(HallucinationError, match="STORE_999"):
            validate_localized_text_no_hallucination(
                "STORE_014와 STORE_999를 방문하세요.", route_json
            )


class TestValidateNoDistortedEta:
    def test_passes_when_eta_matches_known_value(self):
        route_json = make_route_json(eta_walk_min=6)
        validate_no_distorted_eta("도보 6분 거리입니다.", route_json)  # no raise
        validate_no_distorted_eta("A 6-minute walk away.", route_json)  # no raise

    def test_raises_when_eta_does_not_match_known_value(self):
        route_json = make_route_json(eta_walk_min=6)
        with pytest.raises(HallucinationError, match="12"):
            validate_no_distorted_eta("도보 12분 거리입니다.", route_json)

    def test_passes_when_text_has_no_eta_mention(self):
        route_json = make_route_json(eta_walk_min=6)
        validate_no_distorted_eta("바다뷰가 아름다운 곳입니다.", route_json)  # no raise


#
# --- SPEC-MERCHANT-001 (Phase 3 merchant multilingual content) validation tests ---
#


def make_merchant_profile(business_type: Category = Category.BAKERY) -> MerchantProfile:
    return MerchantProfile(
        store_id="STORE_014",
        name="영일대 브레드하우스",
        business_type=business_type,
        offerings=[Offering(item="소금빵", features=["매일 아침 직접 반죽", "겉바속촉"])],
    )


def make_recent_reviews() -> list[RecentReview]:
    return [
        RecentReview(
            rating=5, text="바다뷰가 정말 좋고 빵이 맛있어요", sentiment=ReviewSentiment.POSITIVE
        ),
        RecentReview(rating=2, text="웨이팅이 너무 길었어요", sentiment=ReviewSentiment.NEGATIVE),
    ]


class TestValidateMerchantContentNoHallucination:
    def test_passes_for_description_grounded_in_offerings_features(self):
        profile = make_merchant_profile()
        validate_merchant_content_no_hallucination(
            "매일 아침 직접 반죽해 겉은 바삭하고 속은 촉촉합니다.", profile, []
        )  # should not raise

    def test_passes_for_text_grounded_in_recent_reviews(self):
        profile = make_merchant_profile()
        reviews = make_recent_reviews()
        validate_merchant_content_no_hallucination(
            "바다뷰가 정말 좋고 빵이 맛있어요 라는 평가를 받았습니다.", profile, reviews
        )  # should not raise

    def test_raises_on_unverified_origin_claim(self):
        profile = make_merchant_profile()
        with pytest.raises(HallucinationError, match="origin"):
            validate_merchant_content_no_hallucination(
                "이탈리아산 밀가루로 만든 소금빵입니다.", profile, []
            )

    def test_raises_on_unverified_award_claim(self):
        profile = make_merchant_profile()
        with pytest.raises(HallucinationError, match="award"):
            validate_merchant_content_no_hallucination("전국 베이커리 대회 금상 수상!", profile, [])

    def test_raises_on_unverified_customer_count_claim(self):
        profile = make_merchant_profile()
        with pytest.raises(HallucinationError, match="customer_count"):
            validate_merchant_content_no_hallucination("누적 방문객 10만 명 돌파!", profile, [])

    def test_raises_on_unverified_author_info_claim_for_bookstore(self):
        profile = make_merchant_profile(business_type=Category.BOOKSTORE)
        text = "이 책의 저자는 국내 유명 인사입니다."
        with pytest.raises(HallucinationError, match="author_info"):
            validate_merchant_content_no_hallucination(text, profile, [])

    def test_passes_when_claim_phrase_is_verbatim_in_whitelist(self):
        profile = MerchantProfile(
            store_id="STORE_014",
            name="영일대 브레드하우스",
            business_type=Category.BAKERY,
            offerings=[Offering(item="소금빵", features=["국내산 밀가루 사용"])],
        )
        validate_merchant_content_no_hallucination(
            "국내산 밀가루로 만듭니다.", profile, []
        )  # no raise


class TestValidateMerchantContentNoHallucinationFalsePositiveRegressions:
    """manager-quality found real false-positive matches against this
    project's actual Pohang subject matter (mountain names, a real statue
    landmark near Jukdo Market, and the native term for Jukdo Market's
    traditional street). None of these should ever raise
    HallucinationError."""

    def test_real_mountain_name_naeyeonsan_does_not_trigger_origin(self):
        profile = make_merchant_profile()
        validate_merchant_content_no_hallucination(
            "내연산 자락에서 자란 재료로 만든 빵입니다.", profile, []
        )  # no raise

    def test_real_mountain_name_unjesan_does_not_trigger_origin(self):
        profile = make_merchant_profile()
        validate_merchant_content_no_hallucination(
            "운제산 자락의 정취를 담은 카페입니다.", profile, []
        )  # no raise

    def test_yi_sun_sin_statue_does_not_trigger_award(self):
        profile = make_merchant_profile()
        validate_merchant_content_no_hallucination(
            "죽도시장 입구의 이순신 장군 동상 근처에 위치한 카페입니다.", profile, []
        )  # no raise

    def test_jukdo_market_jeoja_street_does_not_trigger_author_info(self):
        profile = make_merchant_profile(business_type=Category.BOOKSTORE)
        validate_merchant_content_no_hallucination(
            "죽도시장의 옛 저자거리 정취를 느낄 수 있는 서점입니다.", profile, []
        )  # no raise

    def test_real_hallucinations_are_still_detected_after_narrowing(self):
        # Regression guard: the pattern-narrowing fix above must not
        # accidentally suppress genuine hallucination detection.
        profile = make_merchant_profile()

        with pytest.raises(HallucinationError, match="origin"):
            validate_merchant_content_no_hallucination(
                "이탈리아산 유기농 원두로 만든 빵입니다.", profile, []
            )

        with pytest.raises(HallucinationError, match="customer_count"):
            validate_merchant_content_no_hallucination("누적 방문객 10만 명 돌파!", profile, [])

        with pytest.raises(HallucinationError, match="award"):
            validate_merchant_content_no_hallucination("전국 베이커리 문학상 수상!", profile, [])


class TestValidateResponsePolicyCompliance:
    def test_passes_when_reply_has_no_restricted_phrase(self):
        policy = ResponsePolicy(allowed_actions=["다음 방문 시 음료 1잔 제공 쿠폰 안내"])
        validate_response_policy_compliance(
            "불편을 드려 죄송합니다. 다음 방문 시 음료 1잔을 제공해 드리겠습니다.", policy
        )  # no raise

    def test_passes_when_restricted_phrase_is_covered_by_allowed_actions(self):
        policy = ResponsePolicy(allowed_actions=["전액 환불 안내"])
        validate_response_policy_compliance("전액 환불해드리겠습니다.", policy)  # no raise

    def test_raises_when_refund_promise_is_not_covered_by_allowed_actions(self):
        policy = ResponsePolicy(allowed_actions=["다음 방문 시 음료 1잔 제공 쿠폰 안내"])
        with pytest.raises(ResponsePolicyViolationError, match="환불"):
            validate_response_policy_compliance("전액 환불해드리겠습니다.", policy)

    def test_raises_when_compensation_promise_is_not_covered_by_allowed_actions(self):
        policy = ResponsePolicy(allowed_actions=[])
        with pytest.raises(ResponsePolicyViolationError, match="보상"):
            validate_response_policy_compliance("적절한 보상을 해드리겠습니다.", policy)
