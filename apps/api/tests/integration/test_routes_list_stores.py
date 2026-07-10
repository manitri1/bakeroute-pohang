"""Integration tests for GET /api/routes/stores (corridor store browse list).

Follows the same InMemoryStoreRepository injection pattern as
tests/integration/test_routes_recommend.py. No LLM call is involved for
this endpoint (pure lookup), so no monkeypatching of llm_orchestration is
needed here.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import main
from models.store import Category, Corridor, Store
from routers import routes
from services.store_repository import InMemoryStoreRepository


def make_store(
    store_id: str,
    *,
    name: str = "Test Store",
    category: Category = Category.BAKERY,
    distance_m: float = 400.0,
    eta_walk_min: int = 6,
    review_score: float = 4.0,
    lat: float = 36.05,
    lon: float = 129.38,
    closed: bool = False,
    corridor_ids: list[Corridor] | None = None,
) -> Store:
    return Store(
        store_id=store_id,
        name=name,
        category=category,
        distance_m=distance_m,
        eta_walk_min=eta_walk_min,
        tags=[],
        review_score=review_score,
        lat=lat,
        lon=lon,
        closed=closed,
        corridor_ids=corridor_ids or [Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
    )


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


def override_repository(client: TestClient, repository: InMemoryStoreRepository) -> None:
    main.app.dependency_overrides[routes.get_store_repository] = lambda: repository


BASE_PARAMS = {
    "corridor_id": "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    "spot_lat": 36.0700,
    "spot_lon": 129.3900,
}


class TestNormalCorridorListing:
    def test_returns_stores_sorted_by_distance(self, client: TestClient):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_FAR", distance_m=900.0),
                make_store("STORE_NEAR", distance_m=100.0),
                make_store("STORE_MID", distance_m=500.0),
            ]
        )
        override_repository(client, repo)

        response = client.get("/api/routes/stores", params=BASE_PARAMS)

        assert response.status_code == 200
        body = response.json()
        assert body["corridor_id"] == "CORRIDOR_01_SPACEWALK_YEONGILDAE"
        store_ids_in_order = [s["store_id"] for s in body["stores"]]
        assert store_ids_in_order == ["STORE_NEAR", "STORE_MID", "STORE_FAR"]


class TestClosedStoresExcluded:
    def test_closed_stores_are_not_returned(self, client: TestClient):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_OPEN", distance_m=200.0, closed=False),
                make_store("STORE_CLOSED", distance_m=100.0, closed=True),
            ]
        )
        override_repository(client, repo)

        response = client.get("/api/routes/stores", params=BASE_PARAMS)

        assert response.status_code == 200
        body = response.json()
        store_ids = {s["store_id"] for s in body["stores"]}
        assert store_ids == {"STORE_OPEN"}


class TestOtherCorridorStoresExcluded:
    def test_stores_from_other_corridors_are_not_returned(self, client: TestClient):
        repo = InMemoryStoreRepository(
            [
                make_store(
                    "STORE_IN_CORRIDOR",
                    distance_m=200.0,
                    corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
                ),
                make_store(
                    "STORE_OTHER_CORRIDOR",
                    distance_m=100.0,
                    corridor_ids=[Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
                ),
            ]
        )
        override_repository(client, repo)

        response = client.get("/api/routes/stores", params=BASE_PARAMS)

        assert response.status_code == 200
        body = response.json()
        store_ids = {s["store_id"] for s in body["stores"]}
        assert store_ids == {"STORE_IN_CORRIDOR"}


class TestMissingRequiredQueryParams:
    def test_missing_corridor_id_returns_422(self, client: TestClient):
        repo = InMemoryStoreRepository([make_store("STORE_A")])
        override_repository(client, repo)

        params = {k: v for k, v in BASE_PARAMS.items() if k != "corridor_id"}
        response = client.get("/api/routes/stores", params=params)

        assert response.status_code == 422

    def test_missing_spot_lat_returns_422(self, client: TestClient):
        repo = InMemoryStoreRepository([make_store("STORE_A")])
        override_repository(client, repo)

        params = {k: v for k, v in BASE_PARAMS.items() if k != "spot_lat"}
        response = client.get("/api/routes/stores", params=params)

        assert response.status_code == 422

    def test_missing_spot_lon_returns_422(self, client: TestClient):
        repo = InMemoryStoreRepository([make_store("STORE_A")])
        override_repository(client, repo)

        params = {k: v for k, v in BASE_PARAMS.items() if k != "spot_lon"}
        response = client.get("/api/routes/stores", params=params)

        assert response.status_code == 422
