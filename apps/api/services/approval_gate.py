"""Approval gate guard service (SPEC-APPROVAL-GATE-001 G2/G3).

This module is deliberately pure logic with **no DB or network dependency**
(plan.md §2), so its branch coverage can realistically reach 100%
(acceptance.md §2 quality gate) without any infrastructure in the test
suite. ``ensure_approved`` is the single most important guard in this
SPEC: every backend code path that triggers an external publish action
(SNS posting, Kakao Alimtalk/email dispatch) MUST call it as its first
action (spec.md §4.3), so that a non-``approved`` piece of content can
never reach an external API call -- even if a caller bypasses the frontend
and invokes the service function directly (spec.md G3, acceptance.md
Scenario 1).
"""

from __future__ import annotations

from models.merchant import ApprovalStatus, MerchantContentRecord


class ApprovalRequiredError(RuntimeError):
    """Raised by ``ensure_approved`` when ``content.approval_status`` is not
    ``ApprovalStatus.APPROVED`` (@SPEC:APPROVAL-GATE-001-G3).

    Callers that trigger external publish actions (SNS post, notification
    dispatch) must let this exception abort the operation -- it must never
    be swallowed before the external API call is skipped.
    """


class InvalidApprovalTransitionError(RuntimeError):
    """Raised on an illegal ``approval_status`` state-transition request.

    Per plan.md §1.4, a ``rejected`` record cannot transition directly to
    ``approved`` (and vice versa) -- reaching either terminal state from the
    other requires the content to be regenerated (SPEC-MERCHANT-001) and
    re-registered (G1) as a brand-new record.
    """


def ensure_approved(content: MerchantContentRecord) -> None:
    """@SPEC:APPROVAL-GATE-001-G3 -- raise unless ``content`` is approved.

    Branch coverage (acceptance.md §2):
      1. ``approval_status == APPROVED`` -> returns normally (no exception).
      2. ``approval_status in {PENDING_OWNER_REVIEW, REJECTED}`` -> raises
         ``ApprovalRequiredError``.
    """
    if content.approval_status != ApprovalStatus.APPROVED:
        raise ApprovalRequiredError(
            f"content {content.content_id} is not approved (status={content.approval_status.value})"
        )


def apply_approval(content: MerchantContentRecord) -> MerchantContentRecord:
    """@SPEC:APPROVAL-GATE-001-G2 -- compute the post-approval record.

    Transition rules (plan.md §1.4, acceptance.md §2):
      - ``pending_owner_review -> approved``: normal transition.
      - ``approved -> approved``: idempotent no-op (returns ``content`` as-is
        so a duplicate approval request is harmless).
      - ``rejected -> approved``: disallowed; raises
        ``InvalidApprovalTransitionError`` (a rejected record must be
        regenerated, not directly re-approved).

    This function does not persist anything -- callers (routers) are
    responsible for writing the returned record back to the store.
    """
    if content.approval_status == ApprovalStatus.APPROVED:
        return content
    if content.approval_status == ApprovalStatus.REJECTED:
        raise InvalidApprovalTransitionError(
            f"content {content.content_id} is rejected; "
            "direct rejected -> approved transition is not allowed"
        )
    return content.model_copy(update={"approval_status": ApprovalStatus.APPROVED})


def apply_rejection(content: MerchantContentRecord) -> MerchantContentRecord:
    """@SPEC:APPROVAL-GATE-001-G2 -- compute the post-rejection record.

    Mirrors ``apply_approval``'s transition rules in the opposite direction:
      - ``pending_owner_review -> rejected``: normal transition.
      - ``rejected -> rejected``: idempotent no-op.
      - ``approved -> rejected``: disallowed; raises
        ``InvalidApprovalTransitionError``.
    """
    if content.approval_status == ApprovalStatus.REJECTED:
        return content
    if content.approval_status == ApprovalStatus.APPROVED:
        raise InvalidApprovalTransitionError(
            f"content {content.content_id} is approved; "
            "direct approved -> rejected transition is not allowed"
        )
    return content.model_copy(update={"approval_status": ApprovalStatus.REJECTED})
