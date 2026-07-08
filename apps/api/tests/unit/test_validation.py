"""Unit tests for services.validation (SPEC-ROUTE-001 R3, R4)."""

from __future__ import annotations

import pytest

from models.route import RankedCandidateStore
from models.store import Category, Corridor, ScoreBreakdown, Store
from services.validation import (
    CorridorMismatchError,
    HallucinationError,
    validate_corridor_membership,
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
