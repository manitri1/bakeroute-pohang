"""Localized route copy cache abstraction (SPEC-LOCALE-001 R5).

Mirrors ``services.store_repository``'s three-tier design exactly:

- ``RouteCopyCache``: abstract interface.
- ``SupabaseRouteCopyCache``: production implementation backed by Supabase
  Postgres, using SQLAlchemy with named bind parameters (no f-string/raw
  formatting, matching ``PostGISStoreRepository``'s convention).
- ``InMemoryRouteCopyCache``: in-memory fake used by the default pytest
  suite so CI does not require a live Supabase connection. Tests that must
  exercise the real Postgres cache table are marked ``@pytest.mark.supabase``
  and are skipped automatically when ``SUPABASE_DB_URL`` is not set (see
  ``tests/conftest.py``), exactly like ``PostGISStoreRepository``'s tests.

NOTE (manager-strategy decision #2, approved 2026-07-08): the originally
planned Redis/Celery/Dramatiq caching path is NOT used for SPEC-LOCALE-001.
Only Postgres (Supabase) is implemented, per the user's explicit request.

Cache table schema (documented here; no migration file is created in this
scope per the approved decision — "실제 마이그레이션 파일 생성은 이번 범위 밖"):

    CREATE TABLE route_copy_cache (
        cache_key       TEXT PRIMARY KEY,
        corridor_id     TEXT,
        target_language TEXT,
        summary         TEXT,
        theme_tags      JSONB,
        sns_caption     TEXT,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
    );

NOTE (implementation divergence from spec.md/plan.md's literal cache key
description): the cache key is built from ``route_json.origin`` rather than
``corridor_id``, because SPEC-LOCALE-001's ``route_json`` input schema
(spec.md, and ``models.route.RouteDetail``) does not carry ``corridor_id`` at
that nesting level -- only SPEC-ROUTE-001's top-level
``RouteRecommendationResponse`` does. Adding a new ``corridor_id`` field to
``LocalizeRequest``/``RouteDetail`` was out of scope for this session, so
``origin`` (already present on ``RouteDetail``) is used as the best available
stable route identifier for cache keying. The ``corridor_id`` column above is
still populated by callers that have it available (e.g. from a separate
corridor-aware endpoint), for future TTL/invalidation queries per corridor;
it is optional in ``set()`` and defaults to an empty string.
"""

from __future__ import annotations

import hashlib
import json
import os
from abc import ABC, abstractmethod
from collections.abc import Sequence

from sqlalchemy import Engine, create_engine, text

from models.localize import LocalizedRouteCopy, PhaseTwoStatus, TargetLanguage


def build_cache_key(
    route_identifier: str,
    store_ids: Sequence[str],
    target_language: TargetLanguage,
) -> str:
    """Build a stable cache key from a route identifier + store set + language.

    ``store_ids`` is sorted before hashing so the key is independent of stop
    ordering (the same set of stores in a different order yields the same
    key). Pure function.
    """
    sorted_ids = sorted(store_ids)
    ids_hash = hashlib.sha256("|".join(sorted_ids).encode("utf-8")).hexdigest()[:16]
    return f"{route_identifier}:{ids_hash}:{target_language.value}"


class RouteCopyCache(ABC):
    """Abstract interface for localized route copy caching (R5)."""

    @abstractmethod
    def get(self, cache_key: str) -> LocalizedRouteCopy | None:
        """Return the cached ``LocalizedRouteCopy`` for ``cache_key``, or
        ``None`` on a cache miss."""
        raise NotImplementedError

    @abstractmethod
    def set(self, cache_key: str, copy: LocalizedRouteCopy, *, corridor_id: str = "") -> None:
        """Store ``copy`` under ``cache_key``. ``corridor_id`` is optional
        metadata (see module docstring divergence note) used only by
        implementations that persist it for future invalidation queries."""
        raise NotImplementedError


class InMemoryRouteCopyCache(RouteCopyCache):
    """In-memory fake ``RouteCopyCache`` used by the default pytest suite."""

    def __init__(self) -> None:
        self._store: dict[str, LocalizedRouteCopy] = {}

    def get(self, cache_key: str) -> LocalizedRouteCopy | None:
        return self._store.get(cache_key)

    def set(self, cache_key: str, copy: LocalizedRouteCopy, *, corridor_id: str = "") -> None:
        self._store[cache_key] = copy

    def __len__(self) -> int:
        return len(self._store)


class SupabaseRouteCopyCache(RouteCopyCache):
    """Production cache backed by Supabase Postgres (``route_copy_cache`` table).

    Connection string is read from the ``SUPABASE_DB_URL`` environment
    variable, exactly like ``PostGISStoreRepository``. No network I/O occurs
    at import time or construction time; the SQLAlchemy engine is created
    lazily on first use (or injected directly for testing via the ``engine``
    constructor argument).
    """

    def __init__(self, engine: Engine | None = None) -> None:
        self._engine = engine

    @property
    def engine(self) -> Engine:
        if self._engine is None:
            db_url = os.environ.get("SUPABASE_DB_URL")
            if not db_url:
                raise RuntimeError(
                    "SUPABASE_DB_URL is not set; cannot construct SupabaseRouteCopyCache engine."
                )
            self._engine = create_engine(db_url)
        return self._engine

    def get(self, cache_key: str) -> LocalizedRouteCopy | None:
        query = text(
            """
            SELECT target_language, summary, theme_tags, sns_caption
            FROM route_copy_cache
            WHERE cache_key = :cache_key
            """
        )
        with self.engine.connect() as conn:
            row = conn.execute(query, {"cache_key": cache_key}).mappings().first()

        if row is None:
            return None

        return LocalizedRouteCopy(
            language=TargetLanguage(row["target_language"]),
            summary=row["summary"] or "",
            theme_tags=list(row["theme_tags"] or []),
            sns_caption=row["sns_caption"] or "",
            status=PhaseTwoStatus.SUCCESS,
        )

    def set(self, cache_key: str, copy: LocalizedRouteCopy, *, corridor_id: str = "") -> None:
        query = text(
            """
            INSERT INTO route_copy_cache
                (cache_key, corridor_id, target_language, summary, theme_tags, sns_caption)
            VALUES
                (:cache_key, :corridor_id, :target_language, :summary,
                 :theme_tags::jsonb, :sns_caption)
            ON CONFLICT (cache_key) DO UPDATE SET
                corridor_id = EXCLUDED.corridor_id,
                target_language = EXCLUDED.target_language,
                summary = EXCLUDED.summary,
                theme_tags = EXCLUDED.theme_tags,
                sns_caption = EXCLUDED.sns_caption,
                created_at = now()
            """
        )
        with self.engine.begin() as conn:
            conn.execute(
                query,
                {
                    "cache_key": cache_key,
                    "corridor_id": corridor_id,
                    "target_language": copy.language.value,
                    "summary": copy.summary,
                    "theme_tags": json.dumps(copy.theme_tags),
                    "sns_caption": copy.sns_caption,
                },
            )
