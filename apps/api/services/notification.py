"""Owner approval-request notification stub (SPEC-APPROVAL-GATE-001 G4).

manager-strategy's approved decision (plan.md §1.3): real Kakao Alimtalk /
email dispatch integration is **stubbed, not implemented**, because it
requires external accounts, API keys, and pre-approved message templates
that are unavailable during this implementation session. A dedicated
follow-up SPEC (``SPEC-NOTIFY-001``) is expected to wire up the real
integration; this module only establishes the interface + a logging default
so ``@SPEC:APPROVAL-GATE-001-G4`` ("항상 알림 발송") is structurally
satisfied and independently testable via mock/spy on
``LoggingNotificationSender``.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from models.merchant import MerchantContentRecord

logger = logging.getLogger(__name__)


class NotificationSender(ABC):
    """Abstract interface for owner approval-request notifications (G4)."""

    @abstractmethod
    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        """Notify the store owner that ``content`` is awaiting their review.

        Implementations MUST NOT raise for expected delivery failures where
        avoidable -- callers (routers/merchant.py) additionally guard this
        call so that a notification failure never rolls back G1's
        registration, but a well-behaved sender should still prefer to
        contain its own transient errors.
        """
        raise NotImplementedError


class LoggingNotificationSender(NotificationSender):
    """Default stub sender: logs the notification instead of dispatching it.

    This is the production default (see ``routers.merchant.get_notification_sender``)
    until ``SPEC-NOTIFY-001`` lands a real channel. G4's pytest verification
    is satisfied by asserting this method was called once per new
    registration (mock/spy), per plan.md §1.3.
    """

    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        logger.info(
            "approval request notification (stub, no real dispatch): content_id=%s store_id=%s",
            content.content_id,
            content.store_id,
        )


class KakaoAlimtalkSender(NotificationSender):
    """Kakao Alimtalk channel -- real integration is out of this SPEC's scope.

    TODO(SPEC-NOTIFY-001): wire up the real Kakao Alimtalk Business API
    (account registration, API key, and a pre-approved message template are
    prerequisites unavailable during this implementation session, plan.md
    §1.3).
    """

    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        raise NotImplementedError(
            "KakaoAlimtalkSender is a stub; real integration is SPEC-NOTIFY-001's scope."
        )


class EmailSender(NotificationSender):
    """Email channel (e.g. SendGrid) -- real integration is out of this SPEC's scope.

    TODO(SPEC-NOTIFY-001): wire up the real email dispatch API (account/API
    key provisioning is a prerequisite unavailable during this
    implementation session, plan.md §1.3).
    """

    async def send_approval_request(self, content: MerchantContentRecord) -> None:
        raise NotImplementedError(
            "EmailSender is a stub; real integration is SPEC-NOTIFY-001's scope."
        )
