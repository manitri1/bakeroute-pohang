"""Integration tests for preferred_store_ids on POST /api/routes/recommend
(backend expansion: pick-your-own-stores flow).

Follows the same InMemoryStoreRepository + monkeypatched-LLM pattern as
tests/integration/test_routes_recommend.py.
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
    tags: list[str] | None = None,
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
        tags=tags or [],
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


BASE_REQUEST = {
    "tourist_spot": "스페이스워크",
    "corridor_id": "CORRIDOR_01_SPACEWALK_YEONGILDAE",
    "time_of_day": "14:30",
    "theme_preference": ["sea view", "local bakery"],
    "spot_lat": 36.0700,
    "spot_lon": 129.3900,
    "radius_m": 800.0,
}


def patch_llm(monkeypatch: pytest.MonkeyPatch, result: dict) -> None:
    async def fake_call_llm_for_reasons(*args, **kwargs):
        return result

    monkeypatch.setattr(routes.llm_orchestration, "call_llm_for_reasons", fake_call_llm_for_reasons)


def make_default_repo() -> InMemoryStoreRepository:
    return InMemoryStoreRepository(
        [
            make_store(
                "STORE_A",
                name="Bread House A",
                distance_m=100.0,
                review_score=4.8,
                corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            ),
            make_store(
                "STORE_B",
                name="Cafe Wave",
                category=Category.CAFE,
                distance_m=300.0,
                review_score=4.3,
                corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            ),
            make_store(
                "STORE_C",
                name="Indie Bookstore",
                category=Category.BOOKSTORE,
                distance_m=500.0,
                review_score=4.1,
                corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            ),
            make_store(
                "STORE_CLOSED",
                name="Closed Shop",
                distance_m=150.0,
                review_score=4.9,
                closed=True,
                corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            ),
            make_store(
                "STORE_FAR",
                name="Far Away Shop",
                distance_m=5000.0,
                review_score=4.0,
                corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            ),
            make_store(
                "STORE_OTHER_CORRIDOR",
                name="Other Corridor Shop",
                distance_m=200.0,
                review_score=4.2,
                corridor_ids=[Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
            ),
        ]
    )


class TestPreferredStoreIdsSelection:
    def test_selecting_subset_returns_only_those_stops(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = make_default_repo()
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "Route containing only the hand-picked stores.",
                "stops": [
                    {"store_id": "STORE_A", "reason": "Close by.", "theme_match": []},
                    {"store_id": "STORE_C", "reason": "Unique atmosphere.", "theme_match": []},
                ],
            },
        )

        request = {**BASE_REQUEST, "preferred_store_ids": ["STORE_A", "STORE_C"]}
        response = client.post("/api/routes/recommend", json=request)

        assert response.status_code == 200
        body = response.json()
        stop_ids = {stop["store_id"] for stop in body["route"]["recommended_stops"]}
        assert stop_ids == {"STORE_A", "STORE_C"}


class TestPreferredStoreIdsOtherCorridor:
    def test_id_from_different_corridor_returns_422_naming_the_id(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = make_default_repo()
        override_repository(client, repo)
        patch_llm(monkeypatch, {"route_summary": "", "stops": []})

        request = {**BASE_REQUEST, "preferred_store_ids": ["STORE_OTHER_CORRIDOR"]}
        response = client.post("/api/routes/recommend", json=request)

        assert response.status_code == 422
        assert "STORE_OTHER_CORRIDOR" in response.json()["detail"]


class TestPreferredStoreIdsClosed:
    def test_closed_store_id_returns_422(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = make_default_repo()
        override_repository(client, repo)
        patch_llm(monkeypatch, {"route_summary": "", "stops": []})

        request = {**BASE_REQUEST, "preferred_store_ids": ["STORE_CLOSED"]}
        response = client.post("/api/routes/recommend", json=request)

        assert response.status_code == 422
        assert "STORE_CLOSED" in response.json()["detail"]


class TestPreferredStoreIdsNonexistent:
    def test_nonexistent_store_id_returns_422(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = make_default_repo()
        override_repository(client, repo)
        patch_llm(monkeypatch, {"route_summary": "", "stops": []})

        request = {**BASE_REQUEST, "preferred_store_ids": ["STORE_DOES_NOT_EXIST"]}
        response = client.post("/api/routes/recommend", json=request)

        assert response.status_code == 422
        assert "STORE_DOES_NOT_EXIST" in response.json()["detail"]


class TestPreferredStoreIdsOutsideDefaultRadius:
    def test_id_outside_default_radius_but_within_wide_radius_succeeds(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        # STORE_FAR is 5000m away, well outside BASE_REQUEST's radius_m=800
        # but comfortably inside routers.routes._CORRIDOR_WIDE_RADIUS_M (12000m).
        repo = make_default_repo()
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "A short walk to a distant gem.",
                "stops": [
                    {"store_id": "STORE_FAR", "reason": "Unique experience.", "theme_match": []},
                ],
            },
        )

        request = {**BASE_REQUEST, "preferred_store_ids": ["STORE_FAR"]}
        response = client.post("/api/routes/recommend", json=request)

        assert response.status_code == 200
        body = response.json()
        stop_ids = {stop["store_id"] for stop in body["route"]["recommended_stops"]}
        assert stop_ids == {"STORE_FAR"}


class TestPreferredStoreIdsBackwardCompat:
    def test_omitted_field_and_explicit_empty_list_are_byte_identical(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        llm_result = {
            "route_summary": "Walking route from Spacewalk.",
            "stops": [
                {
                    "store_id": "STORE_A",
                    "reason": "Close and has a sea view.",
                    "theme_match": ["sea view"],
                },
                {"store_id": "STORE_B", "reason": "Convenient to walk to.", "theme_match": []},
            ],
        }

        # Request 1: preferred_store_ids omitted entirely.
        repo1 = make_default_repo()
        override_repository(client, repo1)
        patch_llm(monkeypatch, llm_result)
        response_omitted = client.post("/api/routes/recommend", json=dict(BASE_REQUEST))
        assert response_omitted.status_code == 200

        # Request 2: preferred_store_ids explicitly an empty list.
        repo2 = make_default_repo()
        override_repository(client, repo2)
        patch_llm(monkeypatch, llm_result)
        request_explicit_empty = {**BASE_REQUEST, "preferred_store_ids": []}
        response_explicit_empty = client.post("/api/routes/recommend", json=request_explicit_empty)
        assert response_explicit_empty.status_code == 200

        assert response_omitted.json() == response_explicit_empty.json()
