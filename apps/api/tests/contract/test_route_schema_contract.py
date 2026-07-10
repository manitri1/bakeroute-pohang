"""Contract test: RouteRecommendationResponse.route matches SPEC-LOCALE-001's
expected `route_json` input schema exactly.

SPEC-LOCALE-001's spec.md documents its input schema as:

    {
      "route_json": {
        "origin": "string",
        "recommended_stops": [
          {"store_id", "name", "eta_walk_min", "reason", "theme_match", "category"}
        ],
        "route_summary": "string"
      },
      "target_language": "ko | en | ja",
      "brand_tone": "string"
    }

``route_json`` corresponds exactly to SPEC-ROUTE-001's ``route`` field. This
test asserts field-for-field equivalence so any future drift is caught
immediately (per SPEC-ROUTE-001's "Related SPECs" note: output schema
changes require SPEC-LOCALE-001 review).
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import main
from models.route import PhaseOneStatus, RecommendedStop, RouteDetail, RouteRecommendationResponse
from routers import routes
from services.store_repository import InMemoryStoreRepository
from tests.integration.test_routes_recommend import BASE_REQUEST, make_store, patch_llm

# The exact set of fields SPEC-LOCALE-001 expects inside route_json.
EXPECTED_ROUTE_JSON_FIELDS = {"origin", "recommended_stops", "route_summary"}
# ``category`` was added post-hoc so services.llm_orchestration.localize_one_language
# can apply category-aware theme tag filtering (SPEC-LOCALE-001 Scenario 3).
# ``review_count``/``hours``/``parking_available``/``verified``/
# ``last_verified_at``/``image_url`` were added for the traveler-info
# trust/info badges (hero photo, review count, hours, parking, and an
# "owner-confirmed" freshness badge); see models/route.py NOTE.
EXPECTED_RECOMMENDED_STOP_FIELDS = {
    "store_id",
    "name",
    "eta_walk_min",
    "reason",
    "theme_match",
    "category",
    "review_score",
    "lat",
    "lon",
    "review_count",
    "hours",
    "parking_available",
    "verified",
    "last_verified_at",
    "image_url",
}


class TestRouteDetailStaticSchema:
    def test_route_detail_fields_match_spec_locale_001_route_json(self):
        model_fields = set(RouteDetail.model_fields.keys())
        assert model_fields == EXPECTED_ROUTE_JSON_FIELDS

    def test_recommended_stop_fields_match_spec_locale_001_stop_schema(self):
        model_fields = set(RecommendedStop.model_fields.keys())
        assert model_fields == EXPECTED_RECOMMENDED_STOP_FIELDS

    def test_response_top_level_fields_include_phase_1_status_and_corridor_id(self):
        model_fields = set(RouteRecommendationResponse.model_fields.keys())
        assert {"phase_1_status", "corridor_id", "route"} <= model_fields


class TestRouteDetailRuntimeSchema:
    @pytest.fixture
    def client(self) -> TestClient:
        return TestClient(main.app)

    @pytest.fixture(autouse=True)
    def reset_dependency_overrides(self):
        yield
        main.app.dependency_overrides.clear()

    def test_live_response_route_field_matches_route_json_schema_exactly(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        repo = InMemoryStoreRepository(
            [make_store("STORE_014", distance_m=100.0, review_score=4.8)]
        )
        main.app.dependency_overrides[routes.get_store_repository] = lambda: repo
        patch_llm(
            monkeypatch,
            {
                "route_summary": "동선 요약",
                "stops": [
                    {"store_id": "STORE_014", "reason": "가깝습니다.", "theme_match": ["sea view"]},
                ],
            },
        )

        response = client.post("/api/routes/recommend", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["phase_1_status"] == PhaseOneStatus.SUCCESS.value

        route_json = body["route"]
        assert set(route_json.keys()) == EXPECTED_ROUTE_JSON_FIELDS
        for stop in route_json["recommended_stops"]:
            assert set(stop.keys()) == EXPECTED_RECOMMENDED_STOP_FIELDS
