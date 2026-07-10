"""Unit tests for services.demo_seed_data (SPEC-ROUTE-001 backend expansion).

Validates the shape of the local/dev demo dataset only: this module is never
used by the default pytest suite for routers.routes (every integration test
injects its own InMemoryStoreRepository fixture), so these tests exist
purely to catch data-entry mistakes in the seed data itself (duplicate ids,
wrong per-corridor counts, multi-corridor membership assumptions breaking).
"""

from __future__ import annotations

from collections import Counter

from services.demo_seed_data import seed_demo_stores


def test_seed_demo_stores_returns_thirty_stores():
    stores = seed_demo_stores()
    assert len(stores) == 30


def test_seed_demo_stores_have_unique_store_ids():
    stores = seed_demo_stores()
    ids = [store.store_id for store in stores]
    assert len(ids) == len(set(ids))


def test_seed_demo_stores_have_exactly_ten_per_corridor():
    stores = seed_demo_stores()

    # Each demo store belongs to exactly one corridor in this dataset (no
    # store spans multiple corridors); verify that assumption holds before
    # counting membership, since a multi-corridor store would need to be
    # counted once per corridor it belongs to.
    for store in stores:
        assert len(store.corridor_ids) == 1, (
            f"{store.store_id} belongs to {len(store.corridor_ids)} corridors; "
            "test assumes exactly one"
        )

    corridor_counts = Counter(store.corridor_ids[0] for store in stores)
    assert len(corridor_counts) == 3
    for corridor, count in corridor_counts.items():
        assert count == 10, f"{corridor} has {count} stores, expected 10"
