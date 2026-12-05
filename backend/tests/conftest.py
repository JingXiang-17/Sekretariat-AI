import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# Tests must never touch the real ILMU API.
os.environ.setdefault("ILMU_API_KEY", "test-key")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")


@pytest.fixture(scope="session", autouse=True)
async def _init_db():
    from app.database import init_db
    await init_db()
    yield
