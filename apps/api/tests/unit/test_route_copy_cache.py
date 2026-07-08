"""Unit tests for services.route_copy_cache (SPEC-LOCALE-001 R5).

The default suite exercises only ``InMemoryRouteCopyCache`` and the pure
``build_cache_key`` function. Tests requiring a live Supabase/Postgres
connection are marked ``@pytest.mark.supabase`` and are skipped unless
``SUPABASE_DB_URL`` is set (see tests/conftest.py), exactly mirroring
``tests/unit/test_store_repository.py``'s ``PostGISStoreRepository`` tests.
"""

from __future__ import annotations

import pytest

from models.localize import LocalizedRouteCopy, PhaseTwoStatus, TargetLanguage
from services.route_copy_cache import (
    InMemoryRouteCopyCache,
    SupabaseRouteCopyCache,
    build_cache_key,
)


def make_copy(language: TargetLanguage = TargetLanguage.KO) -> LocalizedRouteCopy:
    return LocalizedRouteCopy(
        language=language,
        summary="스페이스워크에서 도보 6분 거리의 영일대 브레드하우스입니다.",
        theme_tags=["sea view", "local bakery"],
        sns_caption="바다뷰와 빵, 도보 6분",
        status=PhaseTwoStatus.SUCCESS,
    )


class TestBuildCacheKey:
    def test_same_inputs_produce_same_key(self):
        key_a = build_cache_key("스페이스워크", ["STORE_014", "STORE_022"], TargetLanguage.KO)
        key_b = build_cache_key("스페이스워크", ["STORE_014", "STORE_022"], TargetLanguage.KO)
        assert key_a == key_b

    def test_store_id_order_does_not_affect_key(self):
        key_a = build_cache_key("스페이스워크", ["STORE_014", "STORE_022"], TargetLanguage.KO)
        key_b = build_cache_key("스페이스워크", ["STORE_022", "STORE_014"], TargetLanguage.KO)
        assert key_a == key_b

    def test_different_language_produces_different_key(self):
        key_ko = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)
        key_en = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.EN)
        assert key_ko != key_en

    def test_different_route_identifier_produces_different_key(self):
        key_a = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)
        key_b = build_cache_key("호미곶", ["STORE_014"], TargetLanguage.KO)
        assert key_a != key_b

    def test_different_store_set_produces_different_key(self):
        key_a = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)
        key_b = build_cache_key("스페이스워크", ["STORE_014", "STORE_022"], TargetLanguage.KO)
        assert key_a != key_b


class TestInMemoryRouteCopyCache:
    def test_miss_returns_none(self):
        cache = InMemoryRouteCopyCache()
        assert cache.get("nonexistent-key") is None

    def test_set_then_get_returns_stored_copy(self):
        cache = InMemoryRouteCopyCache()
        copy = make_copy()
        key = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)

        cache.set(key, copy)

        assert cache.get(key) == copy

    def test_set_ignores_optional_corridor_id_kwarg(self):
        cache = InMemoryRouteCopyCache()
        copy = make_copy()
        key = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)

        cache.set(key, copy, corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE")

        assert cache.get(key) == copy

    @pytest.mark.asyncio
    async def test_cache_hit_avoids_calling_llm_mock_at_all(self):
        """Quality gate: 'caching 동작 - 캐시 히트 시 LLM 미호출 확인 (mock 호출 카운트 검증)'.

        Simulates the get-or-generate pattern the router (routers/localize.py)
        performs: check the cache first, and only invoke the (mocked) LLM
        generator on a genuine miss. After priming the cache once, a second
        lookup for the same key must not increment the mock's call count.
        """
        cache = InMemoryRouteCopyCache()
        key = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)
        call_count = 0

        async def generate() -> LocalizedRouteCopy:
            nonlocal call_count
            call_count += 1
            return make_copy()

        async def get_or_generate() -> LocalizedRouteCopy:
            cached = cache.get(key)
            if cached is not None:
                return cached
            generated = await generate()
            cache.set(key, generated)
            return generated

        first = await get_or_generate()
        second = await get_or_generate()

        assert first == second
        assert call_count == 1  # the mock LLM generator was called exactly once


class TestSupabaseRouteCopyCache:
    def test_raises_without_supabase_db_url(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
        cache = SupabaseRouteCopyCache()

        with pytest.raises(RuntimeError, match="SUPABASE_DB_URL"):
            _ = cache.engine

    @pytest.mark.supabase
    def test_live_supabase_cache_roundtrip(self):
        """Requires a live Supabase/Postgres connection with the
        ``route_copy_cache`` table (see services/route_copy_cache.py module
        docstring for the DDL). Skipped automatically unless
        ``SUPABASE_DB_URL`` is set (see tests/conftest.py). Not exercised by
        the default CI pytest run.
        """
        cache = SupabaseRouteCopyCache()
        key = build_cache_key("스페이스워크", ["STORE_014"], TargetLanguage.KO)
        copy = make_copy()

        cache.set(key, copy, corridor_id="CORRIDOR_01_SPACEWALK_YEONGILDAE")
        result = cache.get(key)

        assert result is not None
        assert result.language == TargetLanguage.KO
