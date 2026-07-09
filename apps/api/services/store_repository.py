"""Candidate store repository abstraction (SPEC-ROUTE-001 R1).

Two implementations are provided:

- ``PostGISStoreRepository``: production implementation backed by Supabase
  Postgres + PostGIS, using SQLAlchemy for the ``ST_DWithin`` radius query.
- ``InMemoryStoreRepository``: in-memory fake used by the default pytest
  suite so CI does not require a live Supabase/PostGIS connection. Tests
  that must exercise the real PostGIS query are marked ``@pytest.mark.supabase``
  and are skipped automatically when ``SUPABASE_DB_URL`` is not set (see
  ``tests/conftest.py``).
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Sequence

from sqlalchemy import Engine, create_engine, text

from models.store import Corridor, Store

# Walking speed assumption for the deterministic ETA fallback (structure.md
# §5 notes Kakao/Mapbox real integration as a later enhancement; SPEC-ROUTE-001
# scope uses this fixed 4 km/h walking-speed fallback instead).
_WALK_SPEED_M_PER_MIN = 67.0


def calculate_eta_walk_min(distance_m: float) -> int:
    """Deterministic walking ETA fallback: distance_m / 67 (~4 km/h), in minutes.

    Pure function. Real Kakao/Mapbox Directions API integration is out of
    scope for SPEC-ROUTE-001 (see manager-strategy decision #3); this fallback
    is used until that integration lands.
    """
    if distance_m <= 0:
        return 0
    return round(distance_m / _WALK_SPEED_M_PER_MIN)


class StoreRepository(ABC):
    """Abstract interface for candidate store lookups."""

    @abstractmethod
    def find_candidate_stores(
        self,
        spot_lat: float,
        spot_lon: float,
        corridor_id: Corridor,
        radius_m: float,
    ) -> list[Store]:
        """Return open (non-closed) stores within ``radius_m`` of the spot,
        belonging to ``corridor_id``.

        Implementations MUST exclude ``closed=true`` stores (R1) and MUST
        exclude stores that do not belong to ``corridor_id`` (R4).
        """
        raise NotImplementedError


class PostGISStoreRepository(StoreRepository):
    """Production repository backed by Supabase Postgres + PostGIS.

    Connection string is read from the ``SUPABASE_DB_URL`` environment
    variable. This class performs no network I/O at import time; the
    SQLAlchemy engine is created lazily on first use (or injected directly
    for testing via the ``engine`` constructor argument).
    """

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            db_url = os.environ.get("SUPABASE_DB_URL")
            if not db_url:
                raise RuntimeError(
                    "SUPABASE_DB_URL is not set; cannot construct PostGISStoreRepository engine."
                )
            self._engine = create_engine(db_url)
        return self._engine

    def find_candidate_stores(
        self,
        spot_lat: float,
        spot_lon: float,
        corridor_id: Corridor,
        radius_m: float,
    ) -> list[Store]:
        query = text(
            """
            SELECT
                store_id, name, category, review_score, closed, tags,
                corridor_ids,
                ST_Y(location::geometry) AS lat,
                ST_X(location::geometry) AS lon,
                ST_Distance(
                    location::geography,
                    ST_SetSRID(ST_MakePoint(:spot_lon, :spot_lat), 4326)::geography
                ) AS distance_m
            FROM store
            WHERE closed = false
              AND :corridor_id = ANY(corridor_ids)
              AND ST_DWithin(
                    location::geography,
                    ST_SetSRID(ST_MakePoint(:spot_lon, :spot_lat), 4326)::geography,
                    :radius_m
                )
            ORDER BY distance_m ASC
            """
        )
        with self.engine.connect() as conn:
            rows = (
                conn.execute(
                    query,
                    {
                        "spot_lat": spot_lat,
                        "spot_lon": spot_lon,
                        "corridor_id": corridor_id.value,
                        "radius_m": radius_m,
                    },
                )
                .mappings()
                .all()
            )

        stores: list[Store] = []
        for row in rows:
            distance_m = float(row["distance_m"])
            stores.append(
                Store(
                    store_id=row["store_id"],
                    name=row["name"],
                    category=row["category"],
                    distance_m=distance_m,
                    eta_walk_min=calculate_eta_walk_min(distance_m),
                    tags=list(row["tags"] or []),
                    review_score=row["review_score"],
                    lat=float(row["lat"]),
                    lon=float(row["lon"]),
                    closed=row["closed"],
                    corridor_ids=list(row["corridor_ids"] or []),
                )
            )
        return stores


class InMemoryStoreRepository(StoreRepository):
    """In-memory fake ``StoreRepository`` used by the default pytest suite.

    ``eta_walk_min`` on stored ``Store`` instances is treated as authoritative
    if already set; otherwise it is derived from ``distance_m`` via
    ``calculate_eta_walk_min``. Filters applied: ``closed=false`` and
    corridor membership (R1, R4).
    """

    def __init__(self, stores: Sequence[Store] | None = None) -> None:
        self._stores: list[Store] = list(stores or [])

    def add_store(self, store: Store) -> None:
        self._stores.append(store)

    def find_candidate_stores(
        self,
        spot_lat: float,
        spot_lon: float,
        corridor_id: Corridor,
        radius_m: float,
    ) -> list[Store]:
        return [
            store
            for store in self._stores
            if not store.closed
            and corridor_id in store.corridor_ids
            and store.distance_m <= radius_m
        ]
