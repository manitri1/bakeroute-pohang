"""Unit tests for services.validation (SPEC-ROUTE-001 R3, R4)."""

from __future__ import annotations

import pytest

from models.route import RankedCandidateStore, RecommendedStop, RouteDetail
from models.store import Category, Corridor, ScoreBreakdown, Store
from services.validation import (
    CorridorMismatchError,
    HallucinationError,
    normalize_theme_tags,
    validate_corridor_membership,
    validate_localized_text_no_hallucination,
    validate_no_distorted_eta,
    validate_no_exaggeration_phrases,
    validate_no_hallucination,
    validate_no_unknown_store_mentions,
    validate_reason_grounding,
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
