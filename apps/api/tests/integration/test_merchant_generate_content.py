"""E2E integration tests for POST /api/merchant/generate-content (SPEC-MERCHANT-001).

Covers acceptance.md scenarios 1-5. The LLM calls are monkeypatched at the
``services.llm_orchestration.call_llm_for_merchant_*`` level (mirroring
tests/integration/test_localize_route.py's ``call_llm_for_localization``
patch pattern) so no real network access occurs.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from routers import merchant

FIXTURES_DIR = Path(__file__).parent.parent / "fixtures" / "merchant_responses"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    yield
    main.app.dependency_overrides.clear()


BASE_REQUEST = {
    "merchant_profile": {
        "store_id": "STORE_014",
        "name": "영일대 브레드하우스",
        "business_type": "bakery",
        "offerings": [{"item": "소금빵", "features": ["매일 아침 직접 반죽", "겉바속촉"]}],
    },
    "brand_tone": "친근하고 캐주얼한 톤",
    "target_languages": ["ko", "en", "ja"],
    "recent_reviews": [
        {"rating": 5, "text": "바다뷰가 정말 좋고 빵이 맛있어요", "sentiment": "positive"},
        {"rating": 2, "text": "웨이팅이 너무 길었어요", "sentiment": "negative"},
    ],
    "response_policy": {"allowed_actions": ["다음 방문 시 음료 1잔 제공 쿠폰 안내"]},
}

CAFE_REQUEST = {
    "merchant_profile": {
        "store_id": "STORE_050",
        "name": "영일대 오션뷰 카페",
        "business_type": "cafe",
        "offerings": [
            {"item": "핸드드립 커피", "features": ["직접 로스팅한 원두", "깊고 진한 풍미"]}
        ],
    },
    "brand_tone": "친근하고 캐주얼한 톤",
    "target_languages": ["ko"],
    "recent_reviews": [
        {"rating": 5, "text": "커피 향이 정말 좋아요", "sentiment": "positive"},
    ],
    "response_policy": {"allowed_actions": []},
}

BOOKSTORE_REQUEST = {
    "merchant_profile": {
        "store_id": "STORE_031",
        "name": "구룡포 책방골목",
        "business_type": "bookstore",
        "offerings": [
            {
                "item": "제철 시집: 바다의 계절",
                "features": ["구룡포 근대문화역사거리를 배경으로 한 시집", "사장님 강력 추천"],
            }
        ],
    },
    "brand_tone": "잔잔하고 담백한 톤",
    "target_languages": ["ko"],
    "recent_reviews": [],
    "response_policy": {"allowed_actions": []},
}


def patch_llm_normal(
    monkeypatch: pytest.MonkeyPatch,
    offering_fixture: str = "offering_localization_ko.json",
) -> None:
    async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
        fixture_by_language = {
            "ko": offering_fixture,
            "en": "offering_localization_en.json",
            "ja": "offering_localization_ja.json",
        }
        return load_fixture(fixture_by_language[target_language.value])

    async def fake_sns(merchant_profile, brand_tone, **kwargs):
        return load_fixture("sns_drafts_normal.json")

    async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
        return load_fixture("review_replies_normal.json")

    monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering)
    monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
    monkeypatch.setattr(
        merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
    )


class TestScenario1BakeryNormalContentGeneration:
    def test_returns_success_with_all_languages_sns_and_replies(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["phase_3_status"] == "success"
        assert body["approval_status"] == "pending_owner_review"
        assert {o["language"] for o in body["offering_localization"]} == {"ko", "en", "ja"}
        assert len(body["sns_drafts"]) == 3
        assert {d["type"] for d in body["sns_drafts"]} == {
            "short_promo",
            "seasonal_event",
            "storytelling",
        }
        assert len(body["review_replies"]) == 2
        assert {r["review_ref"] for r in body["review_replies"]} == {"positive_01", "negative_01"}


class TestCafeNormalContentGeneration:
    """acceptance.md requires at least one normal-generation test per
    business_type (cafe/bakery/bookstore) at the integration/pipeline level;
    bakery is covered by TestScenario1 and bookstore by TestScenario2 below,
    so this covers the remaining cafe case with the same pattern."""

    def test_returns_success_with_ingredient_focused_offering_description(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
            return load_fixture("offering_localization_cafe_ko.json")

        async def fake_sns(merchant_profile, brand_tone, **kwargs):
            return load_fixture("sns_drafts_normal.json")

        async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
            return load_fixture("review_replies_normal.json")

        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering
        )
        monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
        )

        response = client.post("/api/merchant/generate-content", json=CAFE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        assert body["phase_3_status"] == "success"
        assert body["approval_status"] == "pending_owner_review"
        ko_result = body["offering_localization"][0]
        assert ko_result["status"] == "success"
        description = ko_result["items"][0]["description"]
        # cafe/bakery focus: ingredient/taste-centric wording, not
        # plot-summary/recommendation-reason wording (bookstore's focus).
        assert "풍미" in description or "원두" in description
        assert len(body["sns_drafts"]) == 3
        assert len(body["review_replies"]) == 2


class TestScenario2BookstoreBusinessTypeBranching:
    def test_offering_description_is_plot_focused_not_ingredient_focused(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
            return load_fixture("offering_localization_bookstore_ko.json")

        async def fake_sns(merchant_profile, brand_tone, **kwargs):
            return load_fixture("sns_drafts_normal.json")

        async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
            return {"replies": []}

        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering
        )
        monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
        )

        response = client.post("/api/merchant/generate-content", json=BOOKSTORE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        ko_result = body["offering_localization"][0]
        assert ko_result["status"] == "success"
        description = ko_result["items"][0]["description"]
        assert "재료" not in description
        assert "원재료" not in description
        assert "맛" not in description


class TestScenario3HallucinationDetection:
    def test_hallucinated_offering_description_yields_error_status_not_raw_passthrough(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(
            monkeypatch, offering_fixture="offering_localization_hallucinated_origin.json"
        )

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 200
        body = response.json()
        by_language = {o["language"]: o for o in body["offering_localization"]}
        assert by_language["ko"]["status"] == "error"
        assert by_language["ko"]["items"] == []
        assert body["phase_3_status"] == "error"

    def test_sns_hallucination_aborts_request_with_502(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
            return load_fixture("offering_localization_ko.json")

        async def fake_sns(merchant_profile, brand_tone, **kwargs):
            return load_fixture("sns_drafts_hallucinated.json")

        async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
            return load_fixture("review_replies_normal.json")

        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering
        )
        monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
        )

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 502


class TestScenario4ResponsePolicyViolation:
    def test_unapproved_refund_promise_aborts_request_with_502(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
            return load_fixture("offering_localization_ko.json")

        async def fake_sns(merchant_profile, brand_tone, **kwargs):
            return load_fixture("sns_drafts_normal.json")

        async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
            return load_fixture("review_replies_policy_violation.json")

        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering
        )
        monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
        )

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 502
        assert "validation failed" in response.json()["detail"]


class TestScenario5ApprovalStatusAlwaysPresent:
    @pytest.mark.parametrize(
        ("request_body", "offering_fixture"),
        [
            (BASE_REQUEST, "offering_localization_ko.json"),
            (BOOKSTORE_REQUEST, "offering_localization_bookstore_ko.json"),
        ],
    )
    def test_approval_status_and_no_published_phase_status(
        self,
        client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        request_body: dict,
        offering_fixture: str,
    ):
        async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
            return load_fixture(offering_fixture)

        async def fake_sns(merchant_profile, brand_tone, **kwargs):
            return load_fixture("sns_drafts_normal.json")

        async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
            return {"replies": []}

        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering
        )
        monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
        monkeypatch.setattr(
            merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
        )

        response = client.post("/api/merchant/generate-content", json=request_body)

        assert response.status_code == 200
        body = response.json()
        assert body["approval_status"] == "pending_owner_review"
        assert body["phase_3_status"] in ("success", "error")
        assert body["phase_3_status"] not in ("published", "posted", "sent")
