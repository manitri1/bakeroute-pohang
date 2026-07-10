"""Store and corridor domain models (SPEC-ROUTE-001).

These models represent the curated store catalogue (Phase 0 output) and the
deterministic score breakdown produced by ``services.scoring``.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class Corridor(StrEnum):
    """The three fixed tourist corridors defined for Pohang (structure.md §4.1)."""

    CORRIDOR_01_SPACEWALK_YEONGILDAE = "CORRIDOR_01_SPACEWALK_YEONGILDAE"
    CORRIDOR_02_HOMIGOT_GURYONGPO = "CORRIDOR_02_HOMIGOT_GURYONGPO"
    CORRIDOR_03_JUKDO_CLUSTER = "CORRIDOR_03_JUKDO_CLUSTER"


class Category(StrEnum):
    """Supported business categories for Phase 1 curated stores."""

    CAFE = "cafe"
    BAKERY = "bakery"
    BOOKSTORE = "bookstore"


class ScoreBreakdown(BaseModel):
    """Deterministic 5-factor weighted score breakdown for a candidate store.

    Each factor is expected to be a normalized value in the [0, 1] range,
    computed purely by ``services.scoring.score_store`` (never by the LLM).
    """

    proximity: float = Field(..., ge=0.0, le=1.0)
    dwell_fit: float = Field(..., ge=0.0, le=1.0)
    category_diversity: float = Field(..., ge=0.0, le=1.0)
    travel_friction: float = Field(..., ge=0.0, le=1.0)
    review_quality: float = Field(..., ge=0.0, le=1.0)


class Store(BaseModel):
    """A curated store as returned by the PostGIS radius search (candidate_stores)."""

    store_id: str
    name: str
    category: Category
    distance_m: float = Field(..., ge=0.0)
    eta_walk_min: int = Field(..., ge=0)
    tags: list[str] = Field(default_factory=list)
    review_score: float = Field(..., ge=0.0, le=5.0)
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    closed: bool = False
    corridor_ids: list[Corridor] = Field(
        default_factory=list,
        description="Corridors this store belongs to. Must contain at least one entry.",
    )

    # NOTE (schema expansion for traveler-info trust/info badges): the six
    # fields below (``review_count``, ``hours``, ``parking_available``,
    # ``verified``, ``last_verified_at``, ``image_url``) are demo-seed-only
    # display fields for the traveler result screen (hero photo, review
    # count, hours, parking, and an "owner-confirmed" freshness badge). They
    # are NOT backed by a real ``store`` table migration -- this repo has no
    # such migration; the only schema definition is the inline SQL in
    # ``services/store_repository.py``'s ``PostGISStoreRepository``. All six
    # are optional/defaulted so that production-sourced ``Store`` instances
    # (built from the PostGIS query, which has no columns for these fields)
    # simply resolve to ``None``/``False`` and the client displays nothing
    # for data that doesn't exist, per this codebase's existing principle.
    review_count: int | None = Field(default=None, ge=0)
    hours: str | None = None
    parking_available: bool | None = None
    verified: bool = False
    last_verified_at: date | None = None
    image_url: str | None = None
