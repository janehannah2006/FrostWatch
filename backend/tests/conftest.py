"""Shared Pytest fixtures for Frostwatch backend tests."""

from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api.dependencies import get_database, get_settings  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.repositories.local_repository import SQLiteDatabase  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_test_settings_from_local_dotenv(monkeypatch: pytest.MonkeyPatch):
    """Prevent offline pytest runs from reading backend/.env or touching live AWS."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def test_db(tmp_path: Path) -> SQLiteDatabase:
    """Provide an isolated temporary SQLite database per test."""
    db_file = tmp_path / "test_frostwatch.db"
    return SQLiteDatabase(db_path=str(db_file))


@pytest.fixture()
def client(test_db: SQLiteDatabase) -> TestClient:
    """Provide a FastAPI TestClient wired to an isolated SQLite database."""
    app = create_app()
    app.dependency_overrides[get_database] = lambda: test_db
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None,
        FROSTWATCH_AI_ENABLED=False,
    )
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
