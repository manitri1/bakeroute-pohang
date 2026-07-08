"""External publish trigger stubs, gated by the approval-status guard
(SPEC-APPROVAL-GATE-001 G3, the SPEC's single most important requirement).

Both trigger functions below call ``services.approval_gate.ensure_approved``
as their **first** action, before invoking any publish/dispatch callback.
This is the exact enforcement point acceptance.md's Scenario 1 verifies:
calling either trigger function directly (bypassing the frontend entirely)
on non-``approved`` content must raise ``ApprovalRequiredError`` and the
underlying external API callback must never execute.

Real SNS posting / review-reply-and-Alimtalk dispatch API integration is out
of this SPEC's scope (see the ``TODO`` markers below); the default callbacks
are logging no-ops, analogous to ``services.notification``'s stub senders.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from models.merchant import MerchantContentRecord
from services.approval_gate import ensure_approved

logger = logging.getLogger(__name__)

# Injectable callback type: production code omits it (falls back to the
# ``_default_*_stub`` below); tests supply a mock/fake to assert whether the
# external call happened, without touching any real network client.
PublishCallback = Callable[[MerchantContentRecord], Awaitable[None]]


async def _default_sns_publish_stub(content: MerchantContentRecord) -> None:
    # TODO(SPEC-SNS-PUBLISH-001): wire up the real SNS posting API.
    logger.info("SNS publish (stub, no real dispatch): content_id=%s", content.content_id)


async def _default_review_reply_dispatch_stub(content: MerchantContentRecord) -> None:
    # TODO(SPEC-NOTIFY-001): wire up the real review-reply/Alimtalk dispatch API.
    logger.info("review reply dispatch (stub, no real dispatch): content_id=%s", content.content_id)


async def trigger_sns_publish(
    content: MerchantContentRecord,
    *,
    publish_callback: PublishCallback | None = None,
) -> None:
    """@SPEC:APPROVAL-GATE-001-G3 entry point for SNS post publishing.

    ``ensure_approved(content)`` is called before ``publish_callback``; if
    ``content`` is not yet approved, ``ApprovalRequiredError`` propagates
    from here and ``publish_callback`` is **never invoked**
    (acceptance.md Scenario 1a).
    """
    ensure_approved(content)
    await (publish_callback or _default_sns_publish_stub)(content)


async def trigger_review_reply_dispatch(
    content: MerchantContentRecord,
    *,
    dispatch_callback: PublishCallback | None = None,
) -> None:
    """@SPEC:APPROVAL-GATE-001-G3 entry point for review-reply / Alimtalk
    notification dispatch. Same gate-first pattern as
    ``trigger_sns_publish`` (acceptance.md Scenario 1b).
    """
    ensure_approved(content)
    await (dispatch_callback or _default_review_reply_dispatch_stub)(content)
