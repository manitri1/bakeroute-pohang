"""Unit tests for services.store_repository (SPEC-ROUTE-001 R1, R4).

The default suite exercises only ``InMemoryStoreRepository`` and the pure
``calculate_eta_walk_min`` fallback function. Tests requiring a live
Supabase/PostGIS connection are marked ``@pytest.mark.supabase`` and are
skipped unless ``SUPABASE_DB_URL`` is set (see tests/conftest.py).
"""

from __future__ import annotations

import pytest

from models.store import Category, Corridor, Store
from services.store_repository import (
    InMemoryStoreRepository,
    PostGISStoreRepository,
    calculate_eta_walk_min,
)


def make_store(
    store_id: str,
    *,
    distance_m: float = 400.0,
    closed: bool = False,
    corridor_ids: list[Corridor] | None = None,
    lat: float = 36.05,
    lon: float = 129.38,
) -> Store:
    return Store(
        store_id=store_id,
        name=f"Store {store_id}",
        category=Category.CAFE,
        distance_m=distance_m,
        eta_walk_min=calculate_eta_walk_min(distance_m),
        tags=[],
        review_score=4.0,
        lat=lat,
        lon=lon,
        closed=closed,
        corridor_ids=corridor_ids or [Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
    )


class TestCalculateEtaWalkMin:
    def test_distance_over_walk_speed_gives_expected_minutes(self):
        # 67 m/min walking speed fallback -> 670m should be ~10 minutes.
        assert calculate_eta_walk_min(670.0) == 10

    def test_zero_distance_gives_zero_minutes(self):
        assert calculate_eta_walk_min(0.0) == 0

    def test_negative_distance_is_clamped_to_zero(self):
        assert calculate_eta_walk_min(-50.0) == 0

    def test_is_deterministic(self):
        results = {calculate_eta_walk_min(420.0) for _ in range(20)}
        assert results == {calculate_eta_walk_min(420.0)}


class TestInMemoryStoreRepository:
    def test_filters_closed_stores(self):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_OPEN", closed=False),
                make_store("STORE_CLOSED", closed=True),
            ]
        )

        result = repo.find_candidate_stores(
            spot_lat=36.05,
            spot_lon=129.36,
            corridor_id=Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE,
            radius_m=1000.0,
        )

        assert [s.store_id for s in result] == ["STORE_OPEN"]

    def test_filters_by_corridor_membership(self):
        repo = InMemoryStoreRepository(
            [
                make_store(
                    "STORE_IN_CORRIDOR",
                    corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
                ),
                make_store(
                    "STORE_OTHER_CORRIDOR",
                    corridor_ids=[Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
                ),
            ]
        )

        result = repo.find_candidate_stores(
            spot_lat=36.05,
            spot_lon=129.36,
            corridor_id=Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE,
            radius_m=1000.0,
        )

        assert [s.store_id for s in result] == ["STORE_IN_CORRIDOR"]

    def test_filters_by_radius(self):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_NEAR", distance_m=100.0),
                make_store("STORE_FAR", distance_m=5000.0),
            ]
        )

        result = repo.find_candidate_stores(
            spot_lat=36.05,
            spot_lon=129.36,
            corridor_id=Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE,
            radius_m=1000.0,
        )

        assert [s.store_id for s in result] == ["STORE_NEAR"]

    def test_empty_repository_returns_empty_list(self):
        repo = InMemoryStoreRepository()

        result = repo.find_candidate_stores(
            spot_lat=36.05,
            spot_lon=129.36,
            corridor_id=Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE,
            radius_m=1000.0,
        )

        assert result == []


class TestPostGISStoreRepository:
    def test_raises_without_supabase_db_url(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
        repo = PostGISStoreRepository()

        with pytest.raises(RuntimeError, match="SUPABASE_DB_URL"):
            _ = repo.engine

    @pytest.mark.supabase
    def test_live_postgis_radius_query(self):
        """Requires a live Supabase/PostGIS connection.

        Skipped automatically unless SUPABASE_DB_URL is set (see
        tests/conftest.py). Not exercised by the default CI pytest run.
        """
        repo = PostGISStoreRepository()
        result = repo.find_candidate_stores(
            spot_lat=36.05,
            spot_lon=129.36,
            corridor_id=Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE,
            radius_m=1000.0,
        )
        assert isinstance(result, list)
