"""Unit tests for services.notification (SPEC-APPROVAL-GATE-001 G4).

acceptance.md Scenario 5: LoggingNotificationSender's send method is called
once per new registration; KakaoAlimtalkSender/EmailSender are documented
stubs (plan.md §1.3) that raise NotImplementedError until SPEC-NOTIFY-001.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from models.merchant import ApprovalStatus, MerchantContentRecord
from services.notification import EmailSender, KakaoAlimtalkSender, LoggingNotificationSender


def make_record() -> MerchantContentRecord:
    return MerchantContentRecord(
        content_id="CONTENT_001",
        store_id="STORE_014",
        approval_status=ApprovalStatus.PENDING_OWNER_REVIEW,
        offering_localization=[],
        sns_drafts=[],
        review_replies=[],
        created_at=datetime.now(UTC),
    )


class TestLoggingNotificationSender:
    async def test_send_approval_request_does_not_raise(self):
        sender = LoggingNotificationSender()
        await sender.send_approval_request(make_record())  # must not raise

    async def test_send_approval_request_logs_content_and_store_id(self, caplog):
        sender = LoggingNotificationSender()
        with caplog.at_level("INFO"):
            await sender.send_approval_request(make_record())
        assert "CONTENT_001" in caplog.text
        assert "STORE_014" in caplog.text


class TestKakaoAlimtalkSenderStub:
    async def test_raises_not_implemented(self):
        sender = KakaoAlimtalkSender()
        with pytest.raises(NotImplementedError, match="SPEC-NOTIFY-001"):
            await sender.send_approval_request(make_record())


class TestEmailSenderStub:
    async def test_raises_not_implemented(self):
        sender = EmailSender()
        with pytest.raises(NotImplementedError, match="SPEC-NOTIFY-001"):
            await sender.send_approval_request(make_record())
