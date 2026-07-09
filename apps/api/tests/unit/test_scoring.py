"""Unit tests for services.scoring (SPEC-ROUTE-001 R2).

Focus: determinism, manual weighted-sum cross-check, sort order, closed-store
exclusion, and boundary conditions. This module targets 90%+ coverage per
acceptance.md Quality Gates.
"""

from __future__ import annotations

import pytest

from models.store import Category, Corridor, Store
from services import scoring
from services.scoring import ScoringContext, build_scoring_context, rank_stores, score_store


def make_store(
    store_id: str,
    *,
    category: Category = Category.BAKERY,
    distance_m: float = 400.0,
    eta_walk_min: int = 6,
    tags: list[str] | None = None,
    review_score: float = 4.5,
    lat: float = 36.05,
    lon: float = 129.38,
    closed: bool = False,
) -> Store:
    return Store(
        store_id=store_id,
        name=f"Store {store_id}",
        category=category,
        distance_m=distance_m,
        eta_walk_min=eta_walk_min,
        tags=tags or [],
        review_score=review_score,
        lat=lat,
        lon=lon,
        closed=closed,
        corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
    )


class TestDeterminism:
    def test_same_input_100_times_yields_identical_output(self):
        stores = [
            make_store("STORE_001", distance_m=100.0, review_score=4.8),
            make_store("STORE_002", distance_m=500.0, category=Category.CAFE, review_score=4.2),
            make_store(
                "STORE_003", distance_m=250.0, category=Category.BOOKSTORE, review_score=3.9
            ),
        ]

        first_result = rank_stores(stores)
        first_dump = [r.model_dump() for r in first_result]

        for _ in range(100):
            repeat_result = rank_stores(stores)
            assert [r.model_dump() for r in repeat_result] == first_dump

    def test_score_store_is_pure_across_repeated_calls(self):
        store = make_store("STORE_010", distance_m=300.0)
        context = build_scoring_context([store])

        results = [score_store(store, context).model_dump() for _ in range(50)]
        assert all(r == results[0] for r in results)


class TestWeightedSumManualCalculation:
    def test_weighted_total_matches_manual_calculation(self):
        store = make_store(
            "STORE_014",
            category=Category.BAKERY,
            distance_m=420.0,
            eta_walk_min=6,
            tags=["sea view", "local bakery"],
            review_score=4.6,
        )
        context = ScoringContext(
            theme_preference=("sea view", "local bakery"),
            max_distance_m=420.0,
            category_counts={Category.BAKERY: 1},
            total_open_candidates=1,
        )

        breakdown = score_store(store, context)

        # Manual expectation per the pure-function formulas in scoring.py:
        expected_proximity = 1.0 - (420.0 / 420.0)  # = 0.0 (only candidate == max distance)
        expected_dwell_fit = min(0.6 + 2 * 0.1, 0.8)  # bakery baseline 0.6 + 2 tag overlaps
        expected_category_diversity = 1.0 - (1 / 1)  # = 0.0 (sole category, 100% share)
        expected_travel_friction = 1.0 - (6 / 20.0)
        expected_review_quality = 4.6 / 5.0

        assert breakdown.proximity == pytest.approx(expected_proximity)
        assert breakdown.dwell_fit == pytest.approx(expected_dwell_fit)
        assert breakdown.category_diversity == pytest.approx(expected_category_diversity)
        assert breakdown.travel_friction == pytest.approx(expected_travel_friction)
        assert breakdown.review_quality == pytest.approx(expected_review_quality)

        manual_weighted_total = (
            expected_proximity * scoring.WEIGHTS["proximity"]
            + expected_dwell_fit * scoring.WEIGHTS["dwell_fit"]
            + expected_category_diversity * scoring.WEIGHTS["category_diversity"]
            + expected_travel_friction * scoring.WEIGHTS["travel_friction"]
            + expected_review_quality * scoring.WEIGHTS["review_quality"]
        )
        assert scoring.weighted_total(breakdown) == pytest.approx(manual_weighted_total)

    def test_weights_sum_to_one(self):
        assert sum(scoring.WEIGHTS.values()) == pytest.approx(1.0)


class TestSortOrder:
    def test_rank_stores_sorts_descending_by_weighted_total(self):
        near_excellent = make_store("STORE_A", distance_m=50.0, review_score=4.9, eta_walk_min=2)
        far_mediocre = make_store("STORE_B", distance_m=900.0, review_score=3.0, eta_walk_min=18)

        ranked = rank_stores([near_excellent, far_mediocre])

        assert [s.store_id for s in ranked] == ["STORE_A", "STORE_B"]
        totals = [scoring.weighted_total(s.score_breakdown) for s in ranked]
        assert totals == sorted(totals, reverse=True)

    def test_ties_broken_by_store_id_ascending(self):
        # Identical attributes -> identical scores -> tie broken by store_id.
        store_z = make_store("STORE_Z", distance_m=200.0, review_score=4.0)
        store_a = make_store("STORE_A", distance_m=200.0, review_score=4.0)

        ranked = rank_stores([store_z, store_a])

        assert [s.store_id for s in ranked] == ["STORE_A", "STORE_Z"]


class TestClosedStoreExclusion:
    def test_closed_stores_are_excluded_even_if_passed_in(self):
        open_store = make_store("STORE_OPEN", closed=False)
        closed_store = make_store("STORE_CLOSED", closed=True)

        ranked = rank_stores([open_store, closed_store])

        assert [s.store_id for s in ranked] == ["STORE_OPEN"]
        assert all(not s.closed for s in ranked)

    def test_all_closed_yields_empty_result(self):
        closed_store = make_store("STORE_CLOSED", closed=True)

        ranked = rank_stores([closed_store])

        assert ranked == []


class TestBoundaryValues:
    def test_empty_input_returns_empty_list(self):
        assert rank_stores([]) == []

    def test_zero_max_distance_context_does_not_divide_by_zero(self):
        store = make_store("STORE_ZERO", distance_m=0.0)
        context = ScoringContext(max_distance_m=0.0, total_open_candidates=1)

        breakdown = score_store(store, context)

        assert breakdown.proximity == 0.0

    def test_zero_total_open_candidates_yields_zero_category_diversity(self):
        store = make_store("STORE_LONE")
        context = ScoringContext(max_distance_m=100.0, total_open_candidates=0)

        breakdown = score_store(store, context)

        assert breakdown.category_diversity == 0.0

    def test_review_score_zero_yields_zero_review_quality(self):
        store = make_store("STORE_NOREVIEW", review_score=0.0)
        context = build_scoring_context([store])

        breakdown = score_store(store, context)

        assert breakdown.review_quality == 0.0

    def test_very_long_walk_floors_travel_friction_at_zero(self):
        store = make_store("STORE_FAR_WALK", eta_walk_min=999)
        context = build_scoring_context([store])

        breakdown = score_store(store, context)

        assert breakdown.travel_friction == 0.0

    def test_build_scoring_context_excludes_closed_from_denominator(self):
        open_store = make_store("STORE_OPEN", distance_m=300.0)
        closed_store = make_store("STORE_CLOSED", distance_m=9999.0, closed=True)

        context = build_scoring_context([open_store, closed_store])

        assert context.total_open_candidates == 1
        assert context.max_distance_m == pytest.approx(300.0)
