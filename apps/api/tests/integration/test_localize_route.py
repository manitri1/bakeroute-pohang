"""E2E integration tests for POST /api/routes/localize (SPEC-LOCALE-001).

Covers acceptance.md scenarios 1-3:
  1. Normal 3-language (ko/en/ja) localization
  2. No new-information / no-exaggeration integrity check
  3. Category-aware theme tag normalization

The LLM call is monkeypatched (``services.llm_orchestration.call_llm_for_localization``)
so no real network access occurs; the route copy cache is overridden via
FastAPI's dependency override with a fresh ``InMemoryRouteCopyCache`` per test.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from routers import localize
from services.route_copy_cache import InMemoryRouteCopyCache

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "localize_responses"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


def override_cache(cache: InMemoryRouteCopyCache) -> None:
    main.app.dependency_overrides[localize.get_route_copy_cache] = lambda: cache


BASE_ROUTE_JSON = {
    "origin": "스페이스워크",
    "recommended_stops": [
        {
            "store_id": "STORE_014",
            "name": "영일대 브레드하우스",
            "eta_walk_min": 6,
            "reason": (
                "스페이스워크에서 도보 6분 거리에 있고, "
                "바다뷰 테라스 좌석으로 체류 목적에 잘 맞습니다."
            ),
            "theme_match": ["sea view", "local bakery"],
            "category": "bakery",
            "review_score": 4.6,
            "lat": 36.05,
            "lon": 129.38,
        }
    ],
    "route_summary": (
        "스페이스워크 관람 후 도보 6분 거리의 영일대 브레드하우스에서 "
        "바다를 보며 휴식하는 동선입니다."
    ),
}


def patch_llm_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_call_llm_for_localization(
        route_json, target_language, brand_tone="warm & inviting", **kwargs
    ):
        # Mirrors render_localize_system_prompt's substitution to pick the
        # right fixture without invoking the real renderer/network call.
        fixture_name = {"ko": "normal_ko.json", "en": "normal_en.json", "ja": "normal_ja.json"}[
            target_language.value
        ]
        return load_fixture(fixture_name)

    monkeypatch.setattr(
        localize.llm_orchestration, "call_llm_for_localization", fake_call_llm_for_localization
    )


class TestScenario1NormalThreeLanguageLocalization:
    def test_all_three_languages_return_success_with_grounded_values(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        override_cache(InMemoryRouteCopyCache())
        patch_llm_normal(monkeypatch)

        response = client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["ko", "en", "ja"]},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["phase_2_status"] == "success"
        assert {r["language"] for r in body["results"]} == {"ko", "en", "ja"}
        assert [r["language"] for r in body["results"]] == ["ko", "en", "ja"]

        for result in body["results"]:
            assert result["status"] == "success"
            assert "STORE_014" not in result["summary"]  # store name used, not raw id
            assert "영일대 브레드하우스" in result["summary"] or result["language"] != "ko"
            assert result["summary"]
            assert result["sns_caption"]

    def test_ko_summary_is_one_paragraph_and_preserves_eta(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        override_cache(InMemoryRouteCopyCache())
        patch_llm_normal(monkeypatch)

        response = client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["ko"]},
        )

        assert response.status_code == 200
        body = response.json()
        ko_result = body["results"][0]
        assert ko_result["language"] == "ko"
        assert ko_result["status"] == "success"
        assert "영일대 브레드하우스" in ko_result["summary"]
        assert "6" in ko_result["summary"]  # eta_walk_min preserved verbatim


class TestScenario2IntegrityNoNewInfoNoExaggeration:
    def test_hallucinated_store_id_yields_error_status_for_that_language(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        override_cache(InMemoryRouteCopyCache())

        async def fake_call_llm_for_localization(
            route_json, target_language, brand_tone="warm & inviting", **kwargs
        ):
            if target_language.value == "ko":
                return load_fixture("hallucinated_store_ko.json")
            return load_fixture(
                {"en": "normal_en.json", "ja": "normal_ja.json"}[target_language.value]
            )

        monkeypatch.setattr(
            localize.llm_orchestration,
            "call_llm_for_localization",
            fake_call_llm_for_localization,
        )

        response = client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["ko", "en", "ja"]},
        )

        assert response.status_code == 200
        body = response.json()
        assert body["phase_2_status"] == "error"  # not all languages succeeded
        by_language = {r["language"]: r for r in body["results"]}
        assert by_language["ko"]["status"] == "error"
        assert by_language["en"]["status"] == "success"
        assert by_language["ja"]["status"] == "success"

    def test_exaggeration_phrase_yields_error_status_for_that_language(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        override_cache(InMemoryRouteCopyCache())

        async def fake_call_llm_for_localization(
            route_json, target_language, brand_tone="warm & inviting", **kwargs
        ):
            if target_language.value == "en":
                return load_fixture("exaggeration_en.json")
            other_fixtures = {"ko": "normal_ko.json", "ja": "normal_ja.json"}
            return load_fixture(other_fixtures[target_language.value])

        monkeypatch.setattr(
            localize.llm_orchestration,
            "call_llm_for_localization",
            fake_call_llm_for_localization,
        )

        response = client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["ko", "en", "ja"]},
        )

        assert response.status_code == 200
        body = response.json()
        by_language = {r["language"]: r for r in body["results"]}
        assert by_language["en"]["status"] == "error"
        assert by_language["ko"]["status"] == "success"


class TestScenario3ThemeTagNormalization:
    def test_theme_tags_do_not_gain_irrelevant_category_specific_tags(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        override_cache(InMemoryRouteCopyCache())
        route_json = {
            "origin": "죽도시장",
            "recommended_stops": [
                {
                    "store_id": "STORE_099",
                    "name": "독립서점 등대",
                    "eta_walk_min": 5,
                    "reason": "도보 이동이 짧고 독립서점 특유의 분위기가 있습니다.",
                    "theme_match": ["indie bookstore", "book cafe"],
                    "category": "bookstore",
                    "review_score": 4.0,
                    "lat": 36.04,
                    "lon": 129.37,
                }
            ],
            "route_summary": "죽도시장 인근 독립서점을 방문하는 동선입니다.",
        }

        async def fake_call_llm_for_localization(
            route_json, target_language, brand_tone="warm & inviting", **kwargs
        ):
            return {
                "summary": (
                    "죽도시장에서 도보 5분 거리의 독립서점 등대를 방문하는 동선입니다. "
                    "조용한 분위기에서 책을 둘러볼 수 있습니다."
                ),
                # LLM (mis)adds an irrelevant cafe-exclusive tag; normalize_theme_tags
                # should drop it since category context is bookstore-specific tags.
                "theme_tags": ["indie bookstore", "book cafe", "specialty coffee"],
                "sns_caption": "책과 여유, 도보 5분",
            }

        monkeypatch.setattr(
            localize.llm_orchestration,
            "call_llm_for_localization",
            fake_call_llm_for_localization,
        )

        response = client.post(
            "/api/routes/localize",
            json={"route_json": route_json, "target_languages": ["ko"]},
        )

        assert response.status_code == 200
        body = response.json()
        result = body["results"][0]
        assert result["status"] == "success"
        assert "indie bookstore" in result["theme_tags"]
        assert "book cafe" in result["theme_tags"]
        # The stop's category is "bookstore" (uniform across the route), so
        # normalize_theme_tags must actually drop the cafe-exclusive tag --
        # this assertion fails if category filtering is not wired through
        # the real pipeline (regression guard for the fix that added
        # RecommendedStop.category and threaded it into localize_one_language).
        assert "specialty coffee" not in result["theme_tags"]


class TestCachingBehavior:
    def test_second_request_for_same_route_and_language_is_served_from_cache(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        cache = InMemoryRouteCopyCache()
        override_cache(cache)
        call_count = 0

        async def counting_call_llm_for_localization(
            route_json, target_language, brand_tone="warm & inviting", **kwargs
        ):
            nonlocal call_count
            call_count += 1
            return load_fixture("normal_ko.json")

        monkeypatch.setattr(
            localize.llm_orchestration,
            "call_llm_for_localization",
            counting_call_llm_for_localization,
        )

        payload = {"route_json": BASE_ROUTE_JSON, "target_languages": ["ko"]}

        first_response = client.post("/api/routes/localize", json=payload)
        second_response = client.post("/api/routes/localize", json=payload)

        assert first_response.status_code == 200
        assert second_response.status_code == 200
        assert call_count == 1  # second request must be served entirely from cache
        assert first_response.json()["results"] == second_response.json()["results"]

    def test_different_target_language_is_not_served_from_other_languages_cache_entry(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        cache = InMemoryRouteCopyCache()
        override_cache(cache)
        patch_llm_normal(monkeypatch)

        client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["ko"]},
        )
        response = client.post(
            "/api/routes/localize",
            json={"route_json": BASE_ROUTE_JSON, "target_languages": ["en"]},
        )

        assert response.status_code == 200
        assert response.json()["results"][0]["language"] == "en"
