"""Pytest fixtures: isolated sqlite DB + temp storage per test session."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

_TMP = tempfile.mkdtemp(prefix="aiv-test-")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP}/test.db")
os.environ.setdefault("DATA_DIR", str(Path(_TMP) / "data"))
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-prod")
os.environ.setdefault("JOB_BACKEND", "thread")
os.environ.setdefault("IMAGE_PROVIDER", "diagram")

import pytest  # noqa: E402

from app.db.session import init_db, SessionLocal  # noqa: E402
from app.services.storage import get_storage  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _db_ready():
    init_db()
    yield


@pytest.fixture(scope="session")
def db():
    session = SessionLocal()
    yield session
    session.close()


@pytest.fixture(scope="session")
def storage():
    return get_storage()
