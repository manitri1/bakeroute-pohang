"""E2E integration tests for the approval-gate endpoints (SPEC-APPROVAL-GATE-001).

Covers acceptance.md scenarios 2-5:
  - Scenario 2: approval transitions pending_owner_review -> approved, after
    which the external SNS trigger no longer raises.
  - Scenario 3: generate-content always registers pending_owner_review
    (verified here against the *real* SPEC-MERCHANT-001 response, TAG-008).
  - Scenario 4: approving an unknown content_id returns 404.
  - Scenario 5: registration always triggers exactly one notification call,
    and a notification failure does not roll back registration (G4).

The LLM calls are monkeypatched exactly like
tests/integration/test_merchant_generate_content.py so no real network
access occurs; the content store and notification sender are overridden via
FastAPI's dependency override with fresh fakes per test.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
from models.merchant import ApprovalStatus, MerchantContentRecord
from routers import merchant
from services.merchant_content_store import InMemoryMerchantContentStore
from services.notification import NotificationSender
from services.publishing import trigger_sns_publish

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


def override_store(store: InMemoryMerchantContentStore) -> None:
    main.app.dependency_overrides[merchant.get_merchant_content_store] = lambda: store


class CountingNotificationSender(NotificationSender):
    """Call-counting fake used to verify G4 without any real dispatch."""

    def __init__(self) -> None:
        self.calls: list[MerchantContentRecord] = []

    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        self.calls.append(content)


class RaisingNotificationSender(NotificationSender):
    """Simulates an external notification-service outage (G4 resilience check)."""

    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        raise ConnectionError("simulated notification service outage")


def override_notifier(notifier: NotificationSender) -> None:
    main.app.dependency_overrides[merchant.get_notification_sender] = lambda: notifier


class RaceLosingContentStore(InMemoryMerchantContentStore):
    """Simulates a lost optimistic-concurrency race: ``get`` still returns
    the record, but ``update_status`` always reports "no rows updated"
    (as a real conditional ``UPDATE ... WHERE ... AND approval_status =
    :expected`` would when a concurrent request already transitioned the
    row), so the router's 409 "concurrently modified" branch is exercised.
    """

    def update_status(self, content_id, new_status, *, expected_status=None):
        return None


BASE_REQUEST = {
    "merchant_profile": {
        "store_id": "STORE_014",
        "name": "영일대 브레드하우스",
        "business_type": "bakery",
        "offerings": [{"item": "소금빵", "features": ["매일 아침 직접 반죽", "겉바속촉"]}],
    },
    "brand_tone": "친근하고 캐주얼한 톤",
    "target_languages": ["ko"],
    "recent_reviews": [],
    "response_policy": {"allowed_actions": []},
}


def patch_llm_normal(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_offering(merchant_profile, brand_tone, target_language, **kwargs):
        return load_fixture("offering_localization_ko.json")

    async def fake_sns(merchant_profile, brand_tone, **kwargs):
        return load_fixture("sns_drafts_normal.json")

    async def fake_review_reply(merchant_profile, recent_reviews, response_policy, **kwargs):
        return {"replies": []}

    monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_offering", fake_offering)
    monkeypatch.setattr(merchant.llm_orchestration, "call_llm_for_merchant_sns", fake_sns)
    monkeypatch.setattr(
        merchant.llm_orchestration, "call_llm_for_merchant_review_reply", fake_review_reply
    )


class TestScenario3RegistrationAlwaysPending:
    """G1: generate-content's real SPEC-MERCHANT-001 output is always
    registered as pending_owner_review (TAG-008: consumes the real output,
    not a hand-built fixture)."""

    def test_generated_content_is_registered_as_pending_and_exposed_via_header(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        store = InMemoryMerchantContentStore()
        override_store(store)

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 200
        content_id = response.headers["X-Content-Id"]
        assert content_id

        record = store.get(content_id)
        assert record is not None
        assert record.approval_status == ApprovalStatus.PENDING_OWNER_REVIEW
        assert record.store_id == "STORE_014"
        # The stored record carries the exact same generated payload the
        # SPEC-MERCHANT-001 response body returned.
        body = response.json()
        assert [item.model_dump(mode="json") for item in record.sns_drafts] == body["sns_drafts"]

    def test_response_body_schema_is_unchanged_by_registration_side_effects(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(InMemoryMerchantContentStore())

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        body = response.json()
        assert set(body.keys()) == {
            "phase_3_status",
            "approval_status",
            "offering_localization",
            "sns_drafts",
            "review_replies",
        }


class TestScenario5NotificationOnRegistration:
    def test_registration_triggers_exactly_one_notification(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(InMemoryMerchantContentStore())
        notifier = CountingNotificationSender()
        override_notifier(notifier)

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 200
        assert len(notifier.calls) == 1
        assert notifier.calls[0].approval_status == ApprovalStatus.PENDING_OWNER_REVIEW

    def test_notification_failure_does_not_roll_back_registration(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        store = InMemoryMerchantContentStore()
        override_store(store)
        override_notifier(RaisingNotificationSender())

        response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)

        assert response.status_code == 200
        content_id = response.headers["X-Content-Id"]
        assert store.get(content_id) is not None


class TestScenario4ApproveUnknownContentId:
    def test_returns_404_and_does_not_transition_anything(self, client: TestClient):
        override_store(InMemoryMerchantContentStore())

        response = client.post("/api/merchant/content/NOT_EXIST_001/approve")

        assert response.status_code == 404

    def test_reject_unknown_content_id_also_returns_404(self, client: TestClient):
        override_store(InMemoryMerchantContentStore())

        response = client.post("/api/merchant/content/NOT_EXIST_001/reject")

        assert response.status_code == 404


class TestScenario2ApprovalUnblocksExternalPublish:
    """G2 + G3: after POST .../approve, the exact same
    services.approval_gate.ensure_approved guard no longer raises for that
    content, and a (mocked) external SNS publish call is allowed to run."""

    async def test_approve_then_trigger_sns_publish_succeeds(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        store = InMemoryMerchantContentStore()
        override_store(store)

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]

        approve_response = client.post(f"/api/merchant/content/{content_id}/approve")
        assert approve_response.status_code == 200
        assert approve_response.json()["approval_status"] == "approved"

        approved_record = store.get(content_id)
        external_calls = []

        async def fake_external_sns_api(content):
            external_calls.append(content)

        await trigger_sns_publish(approved_record, publish_callback=fake_external_sns_api)
        assert len(external_calls) == 1

    def test_approve_is_idempotent_on_already_approved_content(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(InMemoryMerchantContentStore())

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]
        client.post(f"/api/merchant/content/{content_id}/approve")

        second_response = client.post(f"/api/merchant/content/{content_id}/approve")

        assert second_response.status_code == 200
        assert second_response.json()["approval_status"] == "approved"

    def test_approve_after_reject_returns_409(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(InMemoryMerchantContentStore())

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]
        client.post(f"/api/merchant/content/{content_id}/reject")

        response = client.post(f"/api/merchant/content/{content_id}/approve")

        assert response.status_code == 409

    def test_reject_after_approve_returns_409(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(InMemoryMerchantContentStore())

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]
        client.post(f"/api/merchant/content/{content_id}/approve")

        response = client.post(f"/api/merchant/content/{content_id}/reject")

        assert response.status_code == 409


class TestConcurrentModificationRace:
    """plan.md §3 "상태 전이 경합" risk: a losing conditional update must
    surface as 409, not a silent no-op or 500."""

    def test_approve_returns_409_when_update_status_loses_the_race(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(RaceLosingContentStore())

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]

        response = client.post(f"/api/merchant/content/{content_id}/approve")

        assert response.status_code == 409
        assert "concurrently modified" in response.json()["detail"]

    def test_reject_returns_409_when_update_status_loses_the_race(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ):
        patch_llm_normal(monkeypatch)
        override_store(RaceLosingContentStore())

        generate_response = client.post("/api/merchant/generate-content", json=BASE_REQUEST)
        content_id = generate_response.headers["X-Content-Id"]

        response = client.post(f"/api/merchant/content/{content_id}/reject")

        assert response.status_code == 409
        assert "concurrently modified" in response.json()["detail"]
