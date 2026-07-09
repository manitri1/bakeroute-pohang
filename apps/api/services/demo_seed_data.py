"""Demo seed data for the runtime default ``InMemoryStoreRepository``.

Demo seed data for local/dev runtime only; production should inject a
``PostGISStoreRepository`` (backed by ``SUPABASE_DB_URL``) instead of this
module. This is NOT production data -- it exists purely so that
``POST /api/routes/recommend`` returns non-empty, plausible-looking results
when the API is run standalone (Docker container / ``uv run uvicorn``)
without a live Supabase/PostGIS connection, e.g. for local development demos.

Test suites never use this module: every test that exercises
``routers.routes`` overrides ``get_store_repository`` via
``app.dependency_overrides`` and injects its own fixture
``InMemoryStoreRepository`` (see ``tests/integration/test_routes_recommend.py``),
so changes here have no effect on test behavior (DDD PRESERVE).
"""

from __future__ import annotations

from models.store import Category, Corridor, Store
from services.store_repository import calculate_eta_walk_min


def _store(
    store_id: str,
    name: str,
    category: Category,
    distance_m: float,
    tags: list[str],
    review_score: float,
    corridor_ids: list[Corridor],
    lat: float,
    lon: float,
    *,
    closed: bool = False,
) -> Store:
    """Build a demo ``Store`` with ``eta_walk_min`` derived from ``distance_m``
    via the same deterministic fallback used by ``PostGISStoreRepository``.
    """
    return Store(
        store_id=store_id,
        name=name,
        category=category,
        distance_m=distance_m,
        eta_walk_min=calculate_eta_walk_min(distance_m),
        tags=tags,
        review_score=review_score,
        lat=lat,
        lon=lon,
        closed=closed,
        corridor_ids=corridor_ids,
    )


def seed_demo_stores() -> list[Store]:
    """Return a small set of realistic-looking Pohang demo stores.

    Covers all three fixed corridors (structure.md Section 4.1) and all
    three supported categories (cafe/bakery/bookstore), with plausible
    ``distance_m`` (100-900m, findable within typical ``radius_m`` defaults)
    and ``review_score`` in a believable 3.5-4.8 range. One store
    (``STORE_DEMO_003``) is marked ``closed=True`` to demonstrate that the
    closed-store filter still works with the demo dataset.
    """
    return [
        # --- CORRIDOR_01_SPACEWALK_YEONGILDAE (Yeongildae Beach / Spacewalk) ---
        _store(
            "STORE_DEMO_001",
            "영일대 브레드하우스",
            Category.BAKERY,
            150.0,
            ["sea view", "local bakery"],
            4.7,
            [Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            36.0518,
            129.3884,
        ),
        _store(
            "STORE_DEMO_002",
            "카페 파도소리",
            Category.CAFE,
            350.0,
            ["sea view", "coffee"],
            4.3,
            [Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            36.0532,
            129.3898,
        ),
        _store(
            "STORE_DEMO_003",
            "이대로 서점",
            Category.BOOKSTORE,
            700.0,
            ["indie bookstore", "reading nook"],
            3.8,
            [Corridor.CORRIDOR_01_SPACEWALK_YEONGILDAE],
            36.0398,
            129.3735,
            closed=True,
        ),
        # --- CORRIDOR_02_HOMIGOT_GURYONGPO (Homigot / Guryongpo) ---
        _store(
            "STORE_DEMO_004",
            "호미곶 등대베이커리",
            Category.BAKERY,
            200.0,
            ["sunrise route", "local bakery"],
            4.6,
            [Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
            36.0778,
            129.5695,
        ),
        _store(
            "STORE_DEMO_005",
            "구룡포 커피정거장",
            Category.CAFE,
            450.0,
            ["harbor view", "coffee"],
            4.1,
            [Corridor.CORRIDOR_02_HOMIGOT_GURYONGPO],
            35.9915,
            129.5605,
        ),
        # --- CORRIDOR_03_JUKDO_CLUSTER (Jukdo market cluster) ---
        _store(
            "STORE_DEMO_006",
            "죽도시장 단팥빵집",
            Category.BAKERY,
            120.0,
            ["local bakery", "market snack"],
            4.5,
            [Corridor.CORRIDOR_03_JUKDO_CLUSTER],
            36.0396,
            129.3661,
        ),
        _store(
            "STORE_DEMO_007",
            "책방 죽도",
            Category.BOOKSTORE,
            500.0,
            ["indie bookstore", "local history"],
            3.9,
            [Corridor.CORRIDOR_03_JUKDO_CLUSTER],
            36.0421,
            129.3689,
        ),
        _store(
            "STORE_DEMO_008",
            "죽도 브런치카페",
            Category.CAFE,
            850.0,
            ["family-friendly", "brunch"],
            4.2,
            [Corridor.CORRIDOR_03_JUKDO_CLUSTER],
            36.0448,
            129.3592,
        ),
    ]
