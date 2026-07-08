"""Unit tests for services.publishing (SPEC-APPROVAL-GATE-001 G3).

acceptance.md Scenario 1 (the SPEC's single most important scenario):
calling either external-publish trigger function directly on non-approved
content must raise ApprovalRequiredError, and the underlying (mocked)
external API callback must never execute.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from models.merchant import ApprovalStatus, MerchantContentRecord
from services.approval_gate import ApprovalRequiredError
from services.publishing import trigger_review_reply_dispatch, trigger_sns_publish


def make_record(approval_status: ApprovalStatus) -> MerchantContentRecord:
    return MerchantContentRecord(
        content_id="CONTENT_001",
        store_id="STORE_014",
        approval_status=approval_status,
        offering_localization=[],
        sns_drafts=[],
        review_replies=[],
        created_at=datetime.now(UTC),
    )


class TestTriggerSnsPublishBlocksUnapprovedContent:
    @pytest.mark.parametrize(
        "status", [ApprovalStatus.PENDING_OWNER_REVIEW, ApprovalStatus.REJECTED]
    )
    async def test_raises_and_never_calls_external_api(self, status):
        call_count = 0

        async def fake_external_sns_api(content: MerchantContentRecord) -> None:
            nonlocal call_count
            call_count += 1

        with pytest.raises(ApprovalRequiredError):
            await trigger_sns_publish(make_record(status), publish_callback=fake_external_sns_api)

        assert call_count == 0  # the "real" external API must never be reached

    async def test_approved_content_invokes_the_publish_callback(self):
        call_count = 0

        async def fake_external_sns_api(content: MerchantContentRecord) -> None:
            nonlocal call_count
            call_count += 1

        await trigger_sns_publish(
            make_record(ApprovalStatus.APPROVED), publish_callback=fake_external_sns_api
        )

        assert call_count == 1

    async def test_default_stub_is_used_when_no_callback_given(self):
        # Must not raise and must not require any network access.
        await trigger_sns_publish(make_record(ApprovalStatus.APPROVED))


class TestTriggerReviewReplyDispatchBlocksUnapprovedContent:
    @pytest.mark.parametrize(
        "status", [ApprovalStatus.PENDING_OWNER_REVIEW, ApprovalStatus.REJECTED]
    )
    async def test_raises_and_never_calls_external_api(self, status):
        call_count = 0

        async def fake_external_dispatch_api(content: MerchantContentRecord) -> None:
            nonlocal call_count
            call_count += 1

        with pytest.raises(ApprovalRequiredError):
            await trigger_review_reply_dispatch(
                make_record(status), dispatch_callback=fake_external_dispatch_api
            )

        assert call_count == 0  # the "real" external API must never be reached

    async def test_approved_content_invokes_the_dispatch_callback(self):
        call_count = 0

        async def fake_external_dispatch_api(content: MerchantContentRecord) -> None:
            nonlocal call_count
            call_count += 1

        await trigger_review_reply_dispatch(
            make_record(ApprovalStatus.APPROVED), dispatch_callback=fake_external_dispatch_api
        )

        assert call_count == 1

    async def test_default_stub_is_used_when_no_callback_given(self):
        await trigger_review_reply_dispatch(make_record(ApprovalStatus.APPROVED))
