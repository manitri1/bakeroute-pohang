"""Merchant content approval-queue store (SPEC-APPROVAL-GATE-001 G1/G2).

Mirrors ``services.route_copy_cache``'s three-tier design exactly (ABC +
``InMemory*`` + ``Supabase*``), per plan.md §1.1's explicit reference-pattern
adoption. One structural addition versus that cache: ``update_status``,
because unlike the cache (write-once/overwrite, no state machine), this
store holds records that transition
(``pending_owner_review -> approved``/``rejected``, SPEC-APPROVAL-GATE-001
G2).

- ``MerchantContentStore``: abstract interface.
- ``InMemoryMerchantContentStore``: dict-backed fake used by the default
  pytest suite so CI does not require a live Supabase connection.
- ``SupabaseMerchantContentStore``: production implementation backed by
  Supabase Postgres, using SQLAlchemy with named bind parameters (matching
  ``SupabaseRouteCopyCache``/``PostGISStoreRepository``'s convention).
  Tests exercising the live table are marked ``@pytest.mark.supabase`` and
  are auto-skipped unless ``SUPABASE_DB_URL`` is set (see
  ``tests/conftest.py``).

Table schema (documented here; no migration file is created in this scope,
mirroring ``route_copy_cache.py``'s precedent -- "실제 마이그레이션 파일
생성은 이번 범위 밖"):

    CREATE TABLE merchant_content (
        content_id             TEXT PRIMARY KEY,
        store_id                TEXT NOT NULL,
        approval_status         TEXT NOT NULL DEFAULT 'pending_owner_review',
        offering_localization   JSONB,
        sns_drafts              JSONB,
        review_replies          JSONB,
        created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
    );

Concurrency note (plan.md §3 "상태 전이 경합" risk): ``update_status``
accepts an optional ``expected_status`` guard. When given,
``SupabaseMerchantContentStore`` performs a single conditional
``UPDATE ... WHERE content_id = :id AND approval_status = :expected_status``
so a concurrent double-approval/rejection race is resolved atomically by
Postgres itself (no application-level lock); the losing caller's update
affects zero rows and ``update_status`` returns ``None``, which the router
translates into a 409 response. ``InMemoryMerchantContentStore`` honors the
same ``expected_status`` contract so the two implementations share one
parametrized contract test suite.
"""

from __future__ import annotations

import json
import os
import uuid
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Engine, create_engine, text

from models.merchant import (
    ApprovalStatus,
    MerchantContentRecord,
    MerchantContentResponse,
    OfferingLocalization,
    ReviewReply,
    SnsDraft,
)


class MerchantContentStore(ABC):
    """Abstract interface for the merchant-content approval queue (G1/G2)."""

    @abstractmethod
    def get(self, content_id: str) -> MerchantContentRecord | None:
        """Return the stored ``MerchantContentRecord`` for ``content_id``, or
        ``None`` if it does not exist."""
        raise NotImplementedError

    @abstractmethod
    def save(self, content: MerchantContentResponse, *, store_id: str) -> str:
        """Persist ``content`` as a brand-new record, always with
        ``approval_status=ApprovalStatus.PENDING_OWNER_REVIEW``
        (``@SPEC:APPROVAL-GATE-001-G1`` -- no code path may register a
        record in any other initial state). Returns the newly assigned
        ``content_id`` (a fresh UUID4 hex string)."""
        raise NotImplementedError

    @abstractmethod
    def update_status(
        self,
        content_id: str,
        new_status: ApprovalStatus,
        *,
        expected_status: ApprovalStatus | None = None,
    ) -> MerchantContentRecord | None:
        """Transition the stored record's ``approval_status`` to
        ``new_status``.

        If ``expected_status`` is given, the update is only applied when the
        record's *current* ``approval_status`` equals ``expected_status``
        (optimistic-concurrency guard). Returns the updated record, or
        ``None`` if ``content_id`` does not exist, or the ``expected_status``
        check failed.
        """
        raise NotImplementedError


def _record_from_response(
    content_id: str, content: MerchantContentResponse, *, store_id: str
) -> MerchantContentRecord:
    """Build a fresh ``PENDING_OWNER_REVIEW`` record from a generation
    response (@SPEC:APPROVAL-GATE-001-G1). Shared by both store
    implementations' ``save`` so the "always pending on first write"
    guarantee lives in exactly one place."""
    return MerchantContentRecord(
        content_id=content_id,
        store_id=store_id,
        approval_status=ApprovalStatus.PENDING_OWNER_REVIEW,
        offering_localization=content.offering_localization,
        sns_drafts=content.sns_drafts,
        review_replies=content.review_replies,
        created_at=datetime.now(UTC),
    )


class InMemoryMerchantContentStore(MerchantContentStore):
    """In-memory fake ``MerchantContentStore`` used by the default pytest suite."""

    def __init__(self) -> None:
        self._store: dict[str, MerchantContentRecord] = {}

    def get(self, content_id: str) -> MerchantContentRecord | None:
        return self._store.get(content_id)

    def save(self, content: MerchantContentResponse, *, store_id: str) -> str:
        content_id = uuid.uuid4().hex
        self._store[content_id] = _record_from_response(content_id, content, store_id=store_id)
        return content_id

    def update_status(
        self,
        content_id: str,
        new_status: ApprovalStatus,
        *,
        expected_status: ApprovalStatus | None = None,
    ) -> MerchantContentRecord | None:
        record = self._store.get(content_id)
        if record is None:
            return None
        if expected_status is not None and record.approval_status != expected_status:
            return None
        updated = record.model_copy(update={"approval_status": new_status})
        self._store[content_id] = updated
        return updated

    def __len__(self) -> int:
        return len(self._store)


def _row_to_record(row: Any) -> MerchantContentRecord:
    """Map a raw SQLAlchemy result row to a ``MerchantContentRecord``."""
    return MerchantContentRecord(
        content_id=row["content_id"],
        store_id=row["store_id"],
        approval_status=ApprovalStatus(row["approval_status"]),
        offering_localization=[
            OfferingLocalization(**item) for item in (row["offering_localization"] or [])
        ],
        sns_drafts=[SnsDraft(**item) for item in (row["sns_drafts"] or [])],
        review_replies=[ReviewReply(**item) for item in (row["review_replies"] or [])],
        created_at=row["created_at"],
    )


_SELECT_COLUMNS = """
    content_id, store_id, approval_status, offering_localization,
    sns_drafts, review_replies, created_at
"""


class SupabaseMerchantContentStore(MerchantContentStore):
    """Production store backed by Supabase Postgres (``merchant_content`` table).

    Connection string is read from the ``SUPABASE_DB_URL`` environment
    variable, exactly like ``SupabaseRouteCopyCache``/``PostGISStoreRepository``.
    No network I/O occurs at import time or construction time; the
    SQLAlchemy engine is created lazily on first use (or injected directly
    for testing via the ``engine`` constructor argument).
    """

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            db_url = os.environ.get("SUPABASE_DB_URL")
            if not db_url:
                raise RuntimeError(
                    "SUPABASE_DB_URL is not set; cannot construct "
                    "SupabaseMerchantContentStore engine."
                )
            self._engine = create_engine(db_url)
        return self._engine

    def get(self, content_id: str) -> MerchantContentRecord | None:
        query = text(
            f"""
            SELECT {_SELECT_COLUMNS}
            FROM merchant_content
            WHERE content_id = :content_id
            """
        )
        with self.engine.connect() as conn:
            row = conn.execute(query, {"content_id": content_id}).mappings().first()

        if row is None:
            return None
        return _row_to_record(row)

    def save(self, content: MerchantContentResponse, *, store_id: str) -> str:
        content_id = uuid.uuid4().hex
        query = text(
            """
            INSERT INTO merchant_content
                (content_id, store_id, approval_status, offering_localization,
                 sns_drafts, review_replies)
            VALUES
                (:content_id, :store_id, :approval_status,
                 :offering_localization::jsonb, :sns_drafts::jsonb,
                 :review_replies::jsonb)
            """
        )
        with self.engine.begin() as conn:
            conn.execute(
                query,
                {
                    "content_id": content_id,
                    "store_id": store_id,
                    "approval_status": ApprovalStatus.PENDING_OWNER_REVIEW.value,
                    "offering_localization": json.dumps(
                        [item.model_dump(mode="json") for item in content.offering_localization]
                    ),
                    "sns_drafts": json.dumps(
                        [item.model_dump(mode="json") for item in content.sns_drafts]
                    ),
                    "review_replies": json.dumps(
                        [item.model_dump(mode="json") for item in content.review_replies]
                    ),
                },
            )
        return content_id

    def update_status(
        self,
        content_id: str,
        new_status: ApprovalStatus,
        *,
        expected_status: ApprovalStatus | None = None,
    ) -> MerchantContentRecord | None:
        params: dict[str, Any] = {"content_id": content_id, "new_status": new_status.value}
        where_clause = "content_id = :content_id"
        if expected_status is not None:
            where_clause += " AND approval_status = :expected_status"
            params["expected_status"] = expected_status.value

        query = text(
            f"""
            UPDATE merchant_content
            SET approval_status = :new_status
            WHERE {where_clause}
            RETURNING {_SELECT_COLUMNS}
            """
        )
        with self.engine.begin() as conn:
            row = conn.execute(query, params).mappings().first()

        if row is None:
            return None
        return _row_to_record(row)
