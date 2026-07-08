"""Multilingual route copy router (SPEC-LOCALE-001).

``POST /api/routes/localize`` orchestrates the full Phase 2 pipeline: cache
lookup per requested language -> ``services.llm_orchestration.localize_all_languages``
for cache misses (ko/en/ja in parallel via ``asyncio.gather``) -> cache
write-back for successful results -> response assembly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from models.localize import LocalizedRouteCopy, LocalizeRequest, LocalizeResponse, PhaseTwoStatus
from services import llm_orchestration
from services.route_copy_cache import InMemoryRouteCopyCache, RouteCopyCache, build_cache_key

router = APIRouter(prefix="/api/routes", tags=["localize"])

# Default cache used when no override is supplied via dependency injection.
# Production deployments should override this dependency (e.g. in main.py or
# a startup hook) with a SupabaseRouteCopyCache instance, exactly like
# routers.routes overrides get_store_repository with PostGISStoreRepository.
_default_cache = InMemoryRouteCopyCache()


def get_route_copy_cache() -> RouteCopyCache:
    """FastAPI dependency provider for the route copy cache.

    Overridden in tests via ``app.dependency_overrides`` to inject an
    ``InMemoryRouteCopyCache`` (or a call-counting fake).
    """
    return _default_cache


@router.post("/localize", response_model=LocalizeResponse)
async def localize_route(
    request: LocalizeRequest,
    cache: RouteCopyCache = Depends(get_route_copy_cache),
) -> LocalizeResponse:
    """Localize ``request.route_json`` into every requested language.

    Pipeline (SPEC-LOCALE-001 R1/R2/R3/R4/R5):
    1. Compute a cache key per requested language (route origin + sorted
       store_id set + language, see ``services.route_copy_cache.build_cache_key``
       and its module docstring for why ``origin`` stands in for
       ``corridor_id`` here).
    2. Cache hits are served directly (no LLM call).
    3. Cache misses are generated in parallel via
       ``services.llm_orchestration.localize_all_languages``
       (``asyncio.gather``, R1/R4), then written back to the cache.
    4. Results are returned in the originally requested language order.
    """
    store_ids = [stop.store_id for stop in request.route_json.recommended_stops]

    cache_keys_by_language = {
        language: build_cache_key(request.route_json.origin, store_ids, language)
        for language in request.target_languages
    }

    results: list[LocalizedRouteCopy] = []
    languages_to_generate = []
    for language in request.target_languages:
        cached = cache.get(cache_keys_by_language[language])
        if cached is not None:
            results.append(cached)
        else:
            languages_to_generate.append(language)

    if languages_to_generate:
        generated = await llm_orchestration.localize_all_languages(
            request.route_json,
            languages_to_generate,
            request.brand_tone,
        )
        for copy in generated:
            if copy.status == PhaseTwoStatus.SUCCESS:
                cache.set(
                    cache_keys_by_language[copy.language],
                    copy,
                    corridor_id=request.route_json.origin,
                )
            results.append(copy)

    # Preserve the originally requested language order in the response,
    # regardless of cache-hit/miss ordering above.
    requested_order = {language: index for index, language in enumerate(request.target_languages)}
    results.sort(key=lambda copy: requested_order[copy.language])

    overall_status = (
        PhaseTwoStatus.SUCCESS
        if all(copy.status == PhaseTwoStatus.SUCCESS for copy in results)
        else PhaseTwoStatus.ERROR
    )
    return LocalizeResponse(phase_2_status=overall_status, results=results)
