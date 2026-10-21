import os

# Must be set before importing app modules so the app engine uses SQLite.
os.environ["DATABASE_URL"] = "sqlite://"
# Hermetic suite: supply test SECRET_KEY so tests never depend on local .env or fallback
os.environ["SECRET_KEY"] = "test-secret-key-for-hermetic-testing-only-1234567890"
# Blank the embedding key BEFORE app import so pydantic's
# env_file=".env" cannot pick up the real gitignored .env key during pytest.
# With no key, embed_texts()/aembed_texts() short-circuit to None and every
# semantic/guidance path falls back to keywords — zero OpenRouter quota burn.
# The single opt-in live test re-injects the real key explicitly.
os.environ["OPENROUTER_API_KEY"] = ""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.deps import get_db
from app.db import models  # noqa: F401  (register models on Base.metadata)
from app.db.database import Base
from app.main import app

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


@event.listens_for(engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
    """SQLite ignores FK constraints unless asked; the verified-fact FKs are
    only meaningful in tests when this pragma is on."""
    dbapi_connection.execute("PRAGMA foreign_keys=ON")


@pytest.fixture()
def db_session():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
