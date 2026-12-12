"""Pytest configuration for Open MMM Planner.

Tests marked with `@pytest.mark.slow` (real MCMC sampling with PyMC-Marketing or
Google Meridian) are skipped by default unless `RUN_SLOW=1` is set in the environment.
"""

from __future__ import annotations

import os

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.getenv("RUN_SLOW") == "1":
        return
    skip_slow = pytest.mark.skip(reason="slow MCMC sampling test skipped unless RUN_SLOW=1")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip_slow)
