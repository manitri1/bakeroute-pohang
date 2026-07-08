"""Shared pytest configuration for the BakeRoute API test suite.

Tests marked ``@pytest.mark.supabase`` require a live Supabase/PostGIS
connection (``SUPABASE_DB_URL`` env var) and are auto-skipped otherwise, so
the default CI suite runs entirely against in-memory fakes.
"""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("SUPABASE_DB_URL"):
        return
    skip_supabase = pytest.mark.skip(reason="SUPABASE_DB_URL not set; skipping live Supabase test")
    for item in items:
        if "supabase" in item.keywords:
            item.add_marker(skip_supabase)
