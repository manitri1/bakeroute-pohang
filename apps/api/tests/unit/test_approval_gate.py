"""Unit tests for services.approval_gate (SPEC-APPROVAL-GATE-001 G2/G3).

100% branch coverage target (acceptance.md §2, plan.md §4): every branch of
``ensure_approved``, ``apply_approval``, and ``apply_rejection`` is exercised
here with pure in-memory ``MerchantContentRecord`` fixtures -- no DB/network
dependency required.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from models.merchant import ApprovalStatus, MerchantContentRecord
from services.approval_gate import (
    ApprovalRequiredError,
    InvalidApprovalTransitionError,
    apply_approval,
    apply_rejection,
    ensure_approved,
)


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


class TestEnsureApproved:
    """acceptance.md §2 branch coverage requirement for ensure_approved."""

    def test_approved_content_passes_without_raising(self):
        record = make_record(ApprovalStatus.APPROVED)
        ensure_approved(record)  # must not raise

    @pytest.mark.parametrize(
        "status", [ApprovalStatus.PENDING_OWNER_REVIEW, ApprovalStatus.REJECTED]
    )
    def test_non_approved_content_raises_approval_required_error(self, status):
        record = make_record(status)
        with pytest.raises(ApprovalRequiredError, match="CONTENT_001"):
            ensure_approved(record)


class TestApplyApproval:
    def test_pending_transitions_to_approved(self):
        record = make_record(ApprovalStatus.PENDING_OWNER_REVIEW)
        result = apply_approval(record)
        assert result.approval_status == ApprovalStatus.APPROVED

    def test_approved_is_idempotent_no_op(self):
        record = make_record(ApprovalStatus.APPROVED)
        result = apply_approval(record)
        assert result.approval_status == ApprovalStatus.APPROVED
        assert result is record

    def test_rejected_cannot_transition_to_approved(self):
        record = make_record(ApprovalStatus.REJECTED)
        with pytest.raises(InvalidApprovalTransitionError, match="CONTENT_001"):
            apply_approval(record)


class TestApplyRejection:
    def test_pending_transitions_to_rejected(self):
        record = make_record(ApprovalStatus.PENDING_OWNER_REVIEW)
        result = apply_rejection(record)
        assert result.approval_status == ApprovalStatus.REJECTED

    def test_rejected_is_idempotent_no_op(self):
        record = make_record(ApprovalStatus.REJECTED)
        result = apply_rejection(record)
        assert result.approval_status == ApprovalStatus.REJECTED
        assert result is record

    def test_approved_cannot_transition_to_rejected(self):
        record = make_record(ApprovalStatus.APPROVED)
        with pytest.raises(InvalidApprovalTransitionError, match="CONTENT_001"):
            apply_rejection(record)
