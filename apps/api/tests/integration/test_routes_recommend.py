"""E2E integration tests for POST /api/routes/recommend (SPEC-ROUTE-001).

Covers acceptance.md scenarios 1-4:
  1. Normal recommendation flow
  2. Closed store exclusion
  3. Hallucination prevention
  4. corridor_id consistency defense

The LLM call is monkeypatched (``services.llm_orchestration.call_llm_for_reasons``)
so no real network access occurs; PostGIS is bypassed via an
``InMemoryStoreRepository`` injected through FastAPI's dependency override.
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
    "radius_m": 1000.0,
}


def patch_llm(monkeypatch: pytest.MonkeyPatch, result: dict) -> None:
    async def fake_call_llm_for_reasons(*args, **kwargs):
        return result

    monkeypatch.setattr(routes.llm_orchestration, "call_llm_for_reasons", fake_call_llm_for_reasons)


class TestScenario1NormalFlow:
    def test_success_response_with_valid_stores_and_grounded_reasons(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [
                make_store(
                    "STORE_014",
                    name="영일대 브레드하우스",
                    distance_m=100.0,
                    eta_walk_min=2,
                    tags=["sea view", "local bakery"],
                    review_score=4.8,
                ),
                make_store(
                    "STORE_022",
                    name="독립서점 등대",
                    category=Category.BOOKSTORE,
                    distance_m=300.0,
                    eta_walk_min=5,
                    tags=["indie bookstore"],
                    review_score=4.5,
                ),
                make_store(
                    "STORE_030",
                    name="카페 파도",
                    category=Category.CAFE,
                    distance_m=600.0,
                    eta_walk_min=10,
                    tags=["sea view"],
                    review_score=4.0,
                ),
            ]
        )
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "스페이스워크에서 도보로 이동하는 동선입니다.",
                "stops": [
                    {
                        "store_id": "STORE_014",
                        "reason": "스페이스워크에서 가장 가깝고 바다뷰가 좋습니다.",
                        "theme_match": ["sea view", "local bakery"],
                    },
                    {
                        "store_id": "STORE_022",
                        "reason": "도보 이동이 짧고 독립서점 특유의 분위기가 있습니다.",
                        "theme_match": ["indie bookstore"],
                    },
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["phase_1_status"] == "success"
        assert body["corridor_id"] == "CORRIDOR_01_SPACEWALK_YEONGILDAE"

        stop_ids = {stop["store_id"] for stop in body["route"]["recommended_stops"]}
        assert stop_ids <= {"STORE_014", "STORE_022", "STORE_030"}
        assert stop_ids == {"STORE_014", "STORE_022"}
        assert body["route"]["route_summary"]


class TestScenario2ClosedStoreExclusion:
    def test_closed_store_never_appears_in_recommended_stops(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_OPEN", distance_m=200.0, review_score=4.5, closed=False),
                make_store("STORE_CLOSED", distance_m=150.0, review_score=4.9, closed=True),
            ]
        )
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "영업 중인 매장만 포함한 동선입니다.",
                "stops": [
                    {
                        "store_id": "STORE_OPEN",
                        "reason": "가깝고 이동이 편리합니다.",
                        "theme_match": [],
                    }
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        stop_ids = {stop["store_id"] for stop in body["route"]["recommended_stops"]}
        assert "STORE_CLOSED" not in stop_ids
        assert stop_ids == {"STORE_OPEN"}


class TestScenario3HallucinationPrevention:
    def test_llm_referencing_unknown_store_id_is_rejected(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_014", distance_m=100.0, review_score=4.8),
                make_store("STORE_022", distance_m=300.0, review_score=4.5),
            ]
        )
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "동선 요약",
                "stops": [
                    {"store_id": "STORE_014", "reason": "가깝습니다.", "theme_match": []},
                    {
                        "store_id": "STORE_999",
                        "reason": "candidate_stores에 없는 할루시네이션 매장입니다.",
                        "theme_match": [],
                    },
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 502
        assert "hallucination" in response.json()["detail"].lower()

    def test_response_never_contains_store_ids_outside_candidates(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [
                make_store("STORE_014", distance_m=100.0, review_score=4.8),
                make_store("STORE_022", distance_m=300.0, review_score=4.5),
            ]
        )
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "동선 요약",
                "stops": [
                    {"store_id": "STORE_014", "reason": "가깝습니다.", "theme_match": []},
                    {"store_id": "STORE_022", "reason": "이동이 편리합니다.", "theme_match": []},
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        stop_ids = {stop["store_id"] for stop in body["route"]["recommended_stops"]}
        assert stop_ids == {"STORE_014", "STORE_022"}


class TestScenario4CorridorConsistency:
    def test_all_recommended_stops_match_requested_corridor(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [
                make_store(
                    "STORE_014",
                    distance_m=100.0,
                    review_score=4.8,
                    corridor_ids=[Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
                ),
            ]
        )
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "동선 요약",
                "stops": [
                    {"store_id": "STORE_014", "reason": "가깝습니다.", "theme_match": []},
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["corridor_id"] == "CORRIDOR_01_SPACEWALK_YEONGILDAE"

    def test_store_not_belonging_to_requested_corridor_is_rejected(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        # Simulates corrupted/misconfigured repository data returning a store
        # that does NOT belong to the requested corridor (defense in depth,
        # R4), even though a correct repository implementation should never
        # do this.
        repo = InMemoryStoreRepository()
        mismatched_store = make_store(
            "STORE_ORPHAN",
            distance_m=100.0,
            corridor_ids=[Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
        )
        # Bypass the repository's own corridor filter by adding directly and
        # monkeypatching find_candidate_stores to return it regardless.
        repo.add_store(mismatched_store)

        def broken_find_candidate_stores(*args, **kwargs):
            return [mismatched_store]

        monkeypatch.setattr(repo, "find_candidate_stores", broken_find_candidate_stores)
        override_repository(client, repo)
        patch_llm(
            monkeypatch,
            {
                "route_summary": "동선 요약",
                "stops": [
                    {"store_id": "STORE_ORPHAN", "reason": "가깝습니다.", "theme_match": []},
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 422


class TestNoRecommendableStores:
    def test_no_candidates_yields_error_status_not_500(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository()
        override_repository(client, repo)
        patch_llm(monkeypatch, {"route_summary": "", "stops": []})

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["phase_1_status"] == "error"
        assert body["route"]["recommended_stops"] == []
