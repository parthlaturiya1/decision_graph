"""Pytest fixtures for DecisionGraph tests.

Each test gets a fresh Relate client backed by a temp ``.rl`` store so
tests never contend for the same writer lock.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from decisiongraph.relate_client import RelateClient


@pytest.fixture
def relate_store(tmp_path: Path) -> Path:
    """A unique ``.rl`` store path for this test."""
    return tmp_path / "test.rl"


@pytest.fixture
def client(relate_store: Path) -> RelateClient:
    """A RelateClient bound to a fresh temp store."""
    # Make sure the relate binary is findable on Windows.
    relate_dir = r"C:\Users\HP\AppData\Local\Programs\relate"
    if relate_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = relate_dir + os.pathsep + os.environ.get("PATH", "")
    return RelateClient(relate_store)
