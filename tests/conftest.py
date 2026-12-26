"""Shared fixtures."""

from __future__ import annotations

from pathlib import Path

import pytest

from arlab.domain.seed import build_database
from arlab.domain.tools import Environment
from arlab.harness.store import RunStore
from arlab.tasks.suite import build_suite


@pytest.fixture
def db():
    """A freshly seeded database."""
    return build_database()


@pytest.fixture
def env(db):
    """An environment with transient failures switched off."""
    return Environment(db=db, seed=1, transient_failure_rate=0.0)


@pytest.fixture
def tasks():
    """The full task suite."""
    return build_suite()


@pytest.fixture
def store(tmp_path: Path):
    """An empty run store in a temporary directory."""
    with RunStore(tmp_path / "test.sqlite3") as s:
        yield s
