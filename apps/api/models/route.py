"""Route recommendation request/response models (SPEC-ROUTE-001).

The response schema (``RouteRecommendationResponse``) mirrors the Output Data
JSON schema documented in ``refs/bakeroute_phase_01.md`` §3 exactly, because
``SPEC-LOCALE-001`` inherits this shape as its ``route_json`` input.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field

from models.store import Category, Corridor, ScoreBreakdown, Store


class RankedCandidateStore(Store):
    """A candidate store enriched with its deterministic score breakdown.

    Produced by ``services.scoring.rank_stores`` and consumed by
    ``services.llm_orchestration`` for reason generation.
    """

    score_breakdown: ScoreBreakdown


class RouteRecommendationRequest(BaseModel):
    """Client-facing request body for ``POST /api/routes/recommend``.

    NOTE (implementation divergence from spec.md's documented input schema):
    spec.md's "입력 스키마" reproduces refs/bakeroute_phase_01.md §3 Input Data,
    which actually documents the data assembled internally for the LLM
    reason-generation step (i.e. after PostGIS lookup + scoring), not the
    raw HTTP request body. The raw client request cannot possibly include
    ``ranked_candidate_stores`` because that requires a PostGIS radius query
    and deterministic scoring, both of which are server responsibilities
    (R1, R2). This model therefore accepts only the fields a client can
    actually supply, plus ``spot_lat``/``spot_lon``/``radius_m`` which are
    required to perform the PostGIS radius search but are not spelled out
    in the spec.md schema snippet (the snippet documents business fields
    only). ``ranked_candidate_stores`` is computed internally by
    ``services.store_repository`` + ``services.scoring`` and is never
    accepted from the client.
    """

    tourist_spot: str
    corridor_id: Corridor
    time_of_day: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    theme_preference: list[str] = Field(default_factory=list)
    spot_lat: float = Field(..., ge=-90.0, le=90.0)
    spot_lon: float = Field(..., ge=-180.0, le=180.0)
    radius_m: float = Field(default=800.0, gt=0.0)
    preferred_store_ids: list[str] = Field(default_factory=list)


class StoreListResponse(BaseModel):
    """Response for GET /api/routes/stores -- corridor store browse list.

    Reuses Store directly rather than a separate summary model: every field
    a browse/selection UI needs already exists on Store.
    """

    corridor_id: str
    stores: list[Store]


class PhaseOneStatus(StrEnum):
    """Top-level status of the Phase 1 route recommendation response."""

    SUCCESS = "success"
    ERROR = "error"


class RecommendedStop(BaseModel):
    """A single recommended stop within the assembled route.

    NOTE (schema expansion for SPEC-LOCALE-001 Scenario 3): ``category`` was
    added so that ``services.llm_orchestration.localize_one_language`` can
    pass the stop's business category into
    ``services.validation.normalize_theme_tags``, which drops theme tags
    that are exclusive to other categories (e.g. a "specialty coffee" tag
    leaking onto a bookstore stop). Every ``Store`` already carries a
    ``category`` (models/store.py), so this is a lossless passthrough, not
    new information invented by this model.

    NOTE (schema expansion for trust-signal/map display): ``review_score``,
    ``lat``, and ``lon`` were added so the client can render a review-score
    badge and a map marker for each stop. All three are lossless passthroughs
    from the underlying ``Store`` (models/store.py) -- no new computation is
    performed here, and no information is invented that the ``Store`` does
    not already carry.

    NOTE (schema expansion for traveler-info trust/info badges): ``review_count``,
    ``hours``, ``parking_available``, ``verified``, ``last_verified_at``, and
    ``image_url`` were added so the client can render review-count, hours,
    parking, an "owner-confirmed" freshness badge, and a hero photo for each
    stop. All six are lossless passthroughs from the underlying ``Store``
    (models/store.py) -- no new computation is performed here. They are
    optional/defaulted on ``Store`` and thus on this model too, so
    production-sourced stops (no ``store`` table migration backs these
    fields yet) simply carry ``None``/``False`` and the client displays
    nothing for data that doesn't exist.
    """

    store_id: str
    name: str
    eta_walk_min: int = Field(..., ge=0)
    reason: str
    theme_match: list[str] = Field(default_factory=list)
    category: Category
    review_score: float = Field(..., ge=0.0, le=5.0)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    review_count: int | None = Field(default=None, ge=0)
    hours: str | None = None
    parking_available: bool | None = None
    verified: bool = False
    last_verified_at: date | None = None
    image_url: str | None = None


class RouteDetail(BaseModel):
    """The assembled route: origin, ordered stops, and a natural-language summary."""

    origin: str
    recommended_stops: list[RecommendedStop]
    route_summary: str


class RouteRecommendationResponse(BaseModel):
    """Final response returned by ``POST /api/routes/recommend``.

    Matches refs/bakeroute_phase_01.md §3 Output Data exactly, since
    SPEC-LOCALE-001 depends on this shape as its ``route_json`` input.
    """

    phase_1_status: PhaseOneStatus
    corridor_id: str
    route: RouteDetail
