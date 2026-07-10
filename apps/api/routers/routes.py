"""Tourist route recommendation router (SPEC-ROUTE-001).

``POST /api/routes/recommend`` orchestrates the full Phase 1 pipeline:
PostGIS candidate lookup -> deterministic scoring -> LLM reason generation ->
post-generation validation -> response assembly.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from models.route import (
    PhaseOneStatus,
    RecommendedStop,
    RouteDetail,
    RouteRecommendationRequest,
    RouteRecommendationResponse,
    StoreListResponse,
)
from models.store import Corridor
from services import llm_orchestration, scoring
from services.demo_seed_data import seed_demo_stores
from services.store_repository import InMemoryStoreRepository, StoreRepository
from services.validation import (
    CorridorMismatchError,
    HallucinationError,
    validate_corridor_membership,
    validate_no_hallucination,
    validate_no_unknown_store_mentions,
)

router = APIRouter(prefix="/api/routes", tags=["routes"])

# Wide-radius default for corridor-wide store lookups (browse list, and
# preferred_store_ids resolution). Sized to safely cover CORRIDOR_02's real
# ~9.8km span between its two named tourist spots.
_CORRIDOR_WIDE_RADIUS_M = 12000.0

# Default repository used when no override is supplied via dependency
# injection. Seeded with demo data (services.demo_seed_data) purely so the
# API returns non-empty results out of the box for local/dev runtime (Docker
# container, `uv run uvicorn`) without a live Supabase/PostGIS connection.
# Production deployments should override this dependency (e.g. in main.py or
# a startup hook) with a PostGISStoreRepository instance instead of relying
# on this demo seed data.
_default_repository = InMemoryStoreRepository(seed_demo_stores())


def get_store_repository() -> StoreRepository:
    """FastAPI dependency provider for the store repository.

    Overridden in tests via ``app.dependency_overrides`` to inject an
    ``InMemoryStoreRepository`` seeded with fixture data.
    """
    return _default_repository


@router.get("/stores", response_model=StoreListResponse)
async def list_corridor_stores(
    corridor_id: Corridor,
    spot_lat: float = Query(..., ge=-90.0, le=90.0),
    spot_lon: float = Query(..., ge=-180.0, le=180.0),
    radius_m: float = Query(default=_CORRIDOR_WIDE_RADIUS_M, gt=0.0),
    repository: StoreRepository = Depends(get_store_repository),
) -> StoreListResponse:
    """Browse a corridor's stores (no LLM, no scoring -- pure lookup).

    Intended for a client-side "pick your own stores" UI: sorted by
    distance from the given tourist-spot coordinates, closed stores
    excluded, corridor membership re-validated defensively (R4).
    """
    stores = repository.find_candidate_stores(
        spot_lat=spot_lat, spot_lon=spot_lon, corridor_id=corridor_id, radius_m=radius_m,
    )
    for store in stores:
        try:
            validate_corridor_membership(store, corridor_id)
        except CorridorMismatchError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    stores_sorted = sorted(stores, key=lambda s: s.distance_m)
    return StoreListResponse(corridor_id=corridor_id.value, stores=stores_sorted)


@router.post("/recommend", response_model=RouteRecommendationResponse)
async def recommend_route(
    request: RouteRecommendationRequest,
    repository: StoreRepository = Depends(get_store_repository),
) -> RouteRecommendationResponse:
    """Compute and return a tourist route recommendation.

    Pipeline (SPEC-ROUTE-001 R1/R2/R3/R4):
    1. PostGIS radius search + closed/corridor filtering (repository).
    2. Deterministic 5-factor weighted scoring (services.scoring).
    3. Corridor membership re-validation per store (R4 defense in depth).
    4. LLM reason generation (services.llm_orchestration).
    5. Hallucination + grounding validation (services.validation).
    6. Response assembly matching refs/bakeroute_phase_01.md §3 Output Data.
    """
    candidate_stores = repository.find_candidate_stores(
        spot_lat=request.spot_lat,
        spot_lon=request.spot_lon,
        corridor_id=request.corridor_id,
        radius_m=request.radius_m,
    )

    # Defense in depth: re-validate corridor membership even though the
    # repository is expected to have already filtered by corridor (R4).
    for store in candidate_stores:
        try:
            validate_corridor_membership(store, request.corridor_id)
        except CorridorMismatchError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    if request.preferred_store_ids:
        wide_lookup_stores = repository.find_candidate_stores(
            spot_lat=request.spot_lat, spot_lon=request.spot_lon,
            corridor_id=request.corridor_id,
            radius_m=max(request.radius_m, _CORRIDOR_WIDE_RADIUS_M),
        )
        stores_by_id_lookup = {s.store_id: s for s in wide_lookup_stores}

        requested_ids = list(dict.fromkeys(request.preferred_store_ids))
        missing_ids = [sid for sid in requested_ids if sid not in stores_by_id_lookup]
        if missing_ids:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"preferred_store_ids references store id(s) not found in corridor "
                    f"'{request.corridor_id.value}': {missing_ids}"
                ),
            )

        selected_stores = [stores_by_id_lookup[sid] for sid in requested_ids]
        closed_ids = [s.store_id for s in selected_stores if s.closed]
        if closed_ids:
            raise HTTPException(
                status_code=422,
                detail=f"preferred_store_ids references closed store id(s): {closed_ids}",
            )
        for store in selected_stores:
            try:
                validate_corridor_membership(store, request.corridor_id)
            except CorridorMismatchError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        ranked_stores = scoring.rank_stores(
            selected_stores, theme_preference=request.theme_preference
        )
    else:
        ranked_stores = scoring.rank_stores(
            candidate_stores, theme_preference=request.theme_preference
        )

    if not ranked_stores:
        return RouteRecommendationResponse(
            phase_1_status=PhaseOneStatus.ERROR,
            corridor_id=request.corridor_id.value,
            route=RouteDetail(
                origin=request.tourist_spot,
                recommended_stops=[],
                route_summary="추천 가능한 매장이 없습니다.",
            ),
        )

    llm_result = await llm_orchestration.call_llm_for_reasons(
        tourist_spot=request.tourist_spot,
        corridor_id=request.corridor_id.value,
        time_of_day=request.time_of_day,
        theme_preference=request.theme_preference,
        ranked_candidate_stores=ranked_stores,
    )

    reasons_by_store_id = {stop["store_id"]: stop["reason"] for stop in llm_result["stops"]}

    try:
        validate_no_hallucination(reasons_by_store_id, ranked_stores)
        validate_no_unknown_store_mentions(llm_result.get("route_summary", ""), ranked_stores)
        for stop in llm_result["stops"]:
            validate_no_unknown_store_mentions(stop["reason"], ranked_stores)
    except HallucinationError as exc:
        raise HTTPException(status_code=502, detail=f"LLM hallucination detected: {exc}") from exc

    stores_by_id = {store.store_id: store for store in ranked_stores}
    recommended_stops = [
        RecommendedStop(
            store_id=stop["store_id"],
            name=stores_by_id[stop["store_id"]].name,
            eta_walk_min=stores_by_id[stop["store_id"]].eta_walk_min,
            reason=stop["reason"],
            theme_match=stop.get("theme_match", []),
            category=stores_by_id[stop["store_id"]].category,
            review_score=stores_by_id[stop["store_id"]].review_score,
            lat=stores_by_id[stop["store_id"]].lat,
            lon=stores_by_id[stop["store_id"]].lon,
            review_count=stores_by_id[stop["store_id"]].review_count,
            hours=stores_by_id[stop["store_id"]].hours,
            parking_available=stores_by_id[stop["store_id"]].parking_available,
            verified=stores_by_id[stop["store_id"]].verified,
            last_verified_at=stores_by_id[stop["store_id"]].last_verified_at,
            image_url=stores_by_id[stop["store_id"]].image_url,
        )
        for stop in llm_result["stops"]
        if stop["store_id"] in stores_by_id
    ]

    return RouteRecommendationResponse(
        phase_1_status=PhaseOneStatus.SUCCESS,
        corridor_id=request.corridor_id.value,
        route=RouteDetail(
            origin=request.tourist_spot,
            recommended_stops=recommended_stops,
            route_summary=llm_result.get("route_summary", ""),
        ),
    )
