"""Unit tests for services.merchant_content_store (SPEC-APPROVAL-GATE-001 G1/G2).

The default suite exercises only ``InMemoryMerchantContentStore``. Tests
requiring a live Supabase/Postgres connection are marked
``@pytest.mark.supabase`` and are skipped unless ``SUPABASE_DB_URL`` is set
(see tests/conftest.py), exactly mirroring
``tests/unit/test_route_copy_cache.py``'s ``SupabaseRouteCopyCache`` tests.
"""

from __future__ import annotations

import pytest

from models.merchant import (
    ApprovalStatus,
    LocalizedOfferingItem,
    MerchantContentResponse,
    OfferingLocalization,
    Phase3Status,
    ReviewReply,
    SnsDraft,
    SnsDraftType,
)
from services.merchant_content_store import (
    InMemoryMerchantContentStore,
    SupabaseMerchantContentStore,
)


def make_content_response() -> MerchantContentResponse:
    return MerchantContentResponse(
        phase_3_status=Phase3Status.SUCCESS,
        offering_localization=[
            OfferingLocalization(
                language="ko",
                items=[LocalizedOfferingItem(item="소금빵", description="겉바속촉 소금빵입니다.")],
                status=Phase3Status.SUCCESS,
            )
        ],
        sns_drafts=[SnsDraft(type=SnsDraftType.SHORT_PROMO, text="오늘 갓 구운 소금빵!")],
        review_replies=[ReviewReply(review_ref="positive_01", reply="감사합니다!")],
    )


class TestInMemoryMerchantContentStoreGet:
    def test_miss_returns_none(self):
        store = InMemoryMerchantContentStore()
        assert store.get("nonexistent") is None


class TestInMemoryMerchantContentStoreSave:
    """acceptance.md Scenario 3 (G1): save() always registers pending_owner_review."""

    def test_save_always_registers_pending_owner_review(self):
        store = InMemoryMerchantContentStore()
        content_id = store.save(make_content_response(), store_id="STORE_014")

        record = store.get(content_id)
        assert record is not None
        assert record.approval_status == ApprovalStatus.PENDING_OWNER_REVIEW
        assert record.store_id == "STORE_014"
        assert record.content_id == content_id

    def test_save_preserves_generated_content_payload(self):
        store = InMemoryMerchantContentStore()
        response = make_content_response()
        content_id = store.save(response, store_id="STORE_014")

        record = store.get(content_id)
        assert record is not None
        assert record.offering_localization == response.offering_localization
        assert record.sns_drafts == response.sns_drafts
        assert record.review_replies == response.review_replies

    def test_each_save_assigns_a_unique_content_id(self):
        store = InMemoryMerchantContentStore()
        first_id = store.save(make_content_response(), store_id="STORE_014")
        second_id = store.save(make_content_response(), store_id="STORE_014")
        assert first_id != second_id


class TestInMemoryMerchantContentStoreUpdateStatus:
    def test_update_status_on_unknown_content_id_returns_none(self):
        store = InMemoryMerchantContentStore()
        assert store.update_status("nonexistent", ApprovalStatus.APPROVED) is None

    def test_update_status_transitions_and_returns_updated_record(self):
        store = InMemoryMerchantContentStore()
        content_id = store.save(make_content_response(), store_id="STORE_014")

        updated = store.update_status(content_id, ApprovalStatus.APPROVED)

        assert updated is not None
        assert updated.approval_status == ApprovalStatus.APPROVED
        assert store.get(content_id).approval_status == ApprovalStatus.APPROVED

    def test_update_status_with_matching_expected_status_succeeds(self):
        store = InMemoryMerchantContentStore()
        content_id = store.save(make_content_response(), store_id="STORE_014")

        updated = store.update_status(
            content_id,
            ApprovalStatus.APPROVED,
            expected_status=ApprovalStatus.PENDING_OWNER_REVIEW,
        )

        assert updated is not None
        assert updated.approval_status == ApprovalStatus.APPROVED

    def test_update_status_with_mismatched_expected_status_returns_none(self):
        """Simulates the concurrent-modification race (plan.md §3): a second
        caller's expected_status no longer matches the current status."""
        store = InMemoryMerchantContentStore()
        content_id = store.save(make_content_response(), store_id="STORE_014")
        store.update_status(content_id, ApprovalStatus.APPROVED)

        result = store.update_status(
            content_id,
            ApprovalStatus.REJECTED,
            expected_status=ApprovalStatus.PENDING_OWNER_REVIEW,
        )

        assert result is None
        # the record must be left untouched by the failed conditional update
        assert store.get(content_id).approval_status == ApprovalStatus.APPROVED


class TestSupabaseMerchantContentStore:
    def test_raises_without_supabase_db_url(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
        store = SupabaseMerchantContentStore()

        with pytest.raises(RuntimeError, match="SUPABASE_DB_URL"):
            _ = store.engine

    @pytest.mark.supabase
    def test_live_supabase_save_get_update_roundtrip(self):
        """Requires a live Supabase/Postgres connection with the
        ``merchant_content`` table (see services/merchant_content_store.py
        module docstring for the DDL). Skipped automatically unless
        ``SUPABASE_DB_URL`` is set (see tests/conftest.py). Not exercised by
        the default CI pytest run.
        """
        store = SupabaseMerchantContentStore()
        content_id = store.save(make_content_response(), store_id="STORE_014")

        record = store.get(content_id)
        assert record is not None
        assert record.approval_status == ApprovalStatus.PENDING_OWNER_REVIEW

        updated = store.update_status(
            content_id,
            ApprovalStatus.APPROVED,
            expected_status=ApprovalStatus.PENDING_OWNER_REVIEW,
        )
        assert updated is not None
        assert updated.approval_status == ApprovalStatus.APPROVED
