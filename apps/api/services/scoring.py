"""Deterministic 5-factor weighted scoring for candidate stores (SPEC-ROUTE-001 R2).

This module MUST remain a set of pure functions: no global mutable state, no
randomness, no wall-clock reads, and no I/O. Given the same ``stores`` and
``context`` input, ``rank_stores`` must always return the same output. This
guarantee is what allows Phase 1 to skip LLM-based ranking entirely (see
structure.md §3.1, §8 — "왜 랭킹을 LLM에 위임하지 않는가").

LLM usage is strictly out of scope here; reason generation happens later in
``services.llm_orchestration``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from models.route import RankedCandidateStore
from models.store import Category, ScoreBreakdown, Store

# Weights for the 5-factor weighted sum used to rank candidate stores.
# Sum of weights is intentionally 1.0 so the total score stays in [0, 1].
WEIGHTS: Mapping[str, float] = {
    "proximity": 0.30,
    "dwell_fit": 0.20,
    "category_diversity": 0.15,
    "travel_friction": 0.20,
    "review_quality": 0.15,
}

# Deterministic baseline dwell-time fit per category. These are fixed domain
# constants (not derived from external data), reflecting how well a category
# typically supports a leisurely stop on a walking tourist route.
_CATEGORY_DWELL_BASELINE: Mapping[Category, float] = {
    Category.CAFE: 0.8,
    Category.BAKERY: 0.6,
    Category.BOOKSTORE: 0.9,
}

# A walk longer than this many minutes is considered maximally "frictional"
# (travel_friction floors at 0.0). This is an absolute, context-independent
# threshold so travel_friction does not merely duplicate proximity.
_MAX_COMFORTABLE_WALK_MIN = 20.0

# Maximum bonus dwell_fit can gain from theme/tag overlap, applied in 0.1
# increments per overlapping tag.
_MAX_THEME_DWELL_BOOST = 0.2
_THEME_DWELL_BOOST_STEP = 0.1


@dataclass(frozen=True)
class ScoringContext:
    """Immutable context shared across all stores scored in a single request.

    Attributes:
        theme_preference: User-selected theme tags (e.g. ["sea view"]).
        max_distance_m: Normalization denominator for proximity. Typically the
            maximum ``distance_m`` observed across the current open candidate
            set, so the nearest store(s) score close to 1.0.
        category_counts: Frequency of each category across the open candidate
            set, used to reward under-represented categories (diversity).
        total_open_candidates: Count of open (non-closed) candidates used to
            compute ``category_counts`` shares.
    """

    theme_preference: tuple[str, ...] = ()
    max_distance_m: float = 1000.0
    category_counts: Mapping[Category, int] = field(default_factory=dict)
    total_open_candidates: int = 0


def _clamp01(value: float) -> float:
    """Clamp a float into the inclusive [0.0, 1.0] range."""
    return max(0.0, min(1.0, value))


def _proximity(store: Store, context: ScoringContext) -> float:
    """Higher when ``store.distance_m`` is small relative to the candidate set."""
    if context.max_distance_m <= 0:
        return 0.0
    return _clamp01(1.0 - (store.distance_m / context.max_distance_m))


def _dwell_fit(store: Store, context: ScoringContext) -> float:
    """Category baseline dwell suitability, boosted by theme/tag overlap."""
    baseline = _CATEGORY_DWELL_BASELINE.get(store.category, 0.5)
    theme_set = {t.lower() for t in context.theme_preference}
    tag_set = {t.lower() for t in store.tags}
    overlap = len(theme_set & tag_set)
    boost = min(overlap * _THEME_DWELL_BOOST_STEP, _MAX_THEME_DWELL_BOOST)
    return _clamp01(baseline + boost)


def _category_diversity(store: Store, context: ScoringContext) -> float:
    """Higher when this store's category is rarer within the candidate set."""
    if context.total_open_candidates <= 0:
        return 0.0
    count = context.category_counts.get(store.category, 1)
    share = count / context.total_open_candidates
    return _clamp01(1.0 - share)


def _travel_friction(store: Store) -> float:
    """Higher (less friction) when the walk is short in absolute terms."""
    return _clamp01(1.0 - (store.eta_walk_min / _MAX_COMFORTABLE_WALK_MIN))


def _review_quality(store: Store) -> float:
    """Normalize the 0-5 review score into [0, 1]."""
    return _clamp01(store.review_score / 5.0)


def score_store(store: Store, context: ScoringContext) -> ScoreBreakdown:
    """Compute the deterministic 5-factor score breakdown for a single store.

    Pure function: depends only on ``store`` and ``context`` arguments.
    """
    return ScoreBreakdown(
        proximity=_proximity(store, context),
        dwell_fit=_dwell_fit(store, context),
        category_diversity=_category_diversity(store, context),
        travel_friction=_travel_friction(store),
        review_quality=_review_quality(store),
    )


def weighted_total(breakdown: ScoreBreakdown) -> float:
    """Compute the WEIGHTS-weighted sum of a score breakdown. Pure function."""
    return (
        breakdown.proximity * WEIGHTS["proximity"]
        + breakdown.dwell_fit * WEIGHTS["dwell_fit"]
        + breakdown.category_diversity * WEIGHTS["category_diversity"]
        + breakdown.travel_friction * WEIGHTS["travel_friction"]
        + breakdown.review_quality * WEIGHTS["review_quality"]
    )


def build_scoring_context(
    stores: Sequence[Store],
    theme_preference: Sequence[str] = (),
    max_distance_m: float | None = None,
) -> ScoringContext:
    """Build a ``ScoringContext`` from a candidate store set. Pure function.

    ``stores`` should already be the open (non-closed) candidate set; closed
    stores, if present, are excluded defensively before computing category
    counts and the distance normalization denominator.
    """
    open_stores = [s for s in stores if not s.closed]
    counts = Counter(s.category for s in open_stores)
    inferred_max = max((s.distance_m for s in open_stores), default=0.0) or 1.0
    return ScoringContext(
        theme_preference=tuple(theme_preference),
        max_distance_m=max_distance_m if max_distance_m is not None else inferred_max,
        category_counts=dict(counts),
        total_open_candidates=len(open_stores),
    )


def rank_stores(
    stores: Sequence[Store],
    context: ScoringContext | None = None,
    theme_preference: Sequence[str] = (),
) -> list[RankedCandidateStore]:
    """Rank candidate stores by deterministic weighted score, descending.

    ``closed=true`` stores are defensively excluded here as well (R1 requires
    this to hold even if an upstream repository query fails to filter them).
    Ties are broken by ``store_id`` ascending to guarantee a stable, fully
    deterministic ordering.

    Pure function: no randomness, no I/O, no wall-clock reads. Given the same
    ``stores``/``context``/``theme_preference`` arguments, always returns the
    same output.
    """
    open_stores = [s for s in stores if not s.closed]
    if not open_stores:
        return []

    effective_context = context or build_scoring_context(open_stores, theme_preference)

    scored: list[tuple[float, Store, ScoreBreakdown]] = []
    for store in open_stores:
        breakdown = score_store(store, effective_context)
        total = weighted_total(breakdown)
        scored.append((total, store, breakdown))

    scored.sort(key=lambda item: (-item[0], item[1].store_id))

    return [
        RankedCandidateStore(**store.model_dump(), score_breakdown=breakdown)
        for _, store, breakdown in scored
    ]
