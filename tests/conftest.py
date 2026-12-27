"""Pytest fixtures for the ClawHunt task 5/5 MVP contract tests.

Fresh temp SQLite DB per test session, seeded deterministically
(generate_data.seed, count=40, seed=42). The vault uses an in-memory KMS
(MemoryKMS) so no key files are written; the real backend app is served
with its DB dependency overridden to the test DB.

Role tokens (see backend/app/rbac.py DEMO_TOKENS):
- demo-recruiter (成都, ST-001/ST-002), demo-recruiter-cq （重庆， ST-004)
- demo-station-manager (ST-001), demo-operator （成都）, demo-admin,
  demo-auditor.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (str(REPO_ROOT), str(REPO_ROOT / "backend"), str(REPO_ROOT / "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

TOKENS = {
    "recruiter": "demo-recruiter",
    "recruiter_cq": "demo-recruiter-cq",
    "station_manager": "demo-station-manager",
    "operator": "demo-operator",
    "admin": "demo-admin",
    "auditor": "demo-auditor",
}


def auth_headers(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[role]}"}


@pytest.fixture(scope="session")
def test_db(tmp_path_factory):
    """Create the temp DB, inject the MemoryKMS vault, import the app,
    seed it. Yields a dict with engine / app / summary."""
    db_path = tmp_path_factory.mktemp("clawhunt-test-db") / "test.db"
    db_url = f"sqlite:///{db_path}"
    # CLAW_TEST_PG_URL: run the SAME suite against live PostgreSQL 16
    # (e.g. postgresql+pg8000://clawhunt:clawhunt-dev@localhost:5432/clawhunt_task5_test).
    pg_url = os.environ.get("CLAW_TEST_PG_URL")
    if pg_url:
        db_url = pg_url
    os.environ["DATABASE_URL"] = db_url
    os.environ["STAFF_TOKEN"] = "demo-staff-token"

    from backend.app.deps import set_vault
    from backend.app.vault import MemoryKMS, Vault

    vault = Vault(MemoryKMS())
    set_vault(vault)

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session, sessionmaker

    from backend.app.main import app
    from backend.app.database import get_db
    from backend.app.models import Base

    if pg_url:
        engine = create_engine(db_url)
        Base.metadata.drop_all(engine)
    else:
        engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)

    from generate_data import seed

    with Session(engine) as session:
        summary = seed(session, count=40, seed=42)
        session.commit()

    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _test_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _test_get_db

    yield {"engine": engine, "app": app, "summary": summary,
           "db_url": db_url, "vault": vault}


@pytest.fixture(scope="session")
def client(test_db):
    from fastapi.testclient import TestClient

    with TestClient(test_db["app"], headers=auth_headers("admin")) as c:
        yield c


@pytest.fixture(scope="session")
def anon_client(test_db):
    from fastapi.testclient import TestClient

    with TestClient(test_db["app"]) as c:
        yield c


@pytest.fixture(scope="session")
def db_session(test_db):
    """A raw session factory for direct DB assertions (no-plaintext checks,
    tamper test, fast-forward retention setup)."""
    from sqlalchemy.orm import sessionmaker

    return sessionmaker(bind=test_db["engine"], autoflush=False, autocommit=False)


def role_client(test_db, role: str):
    from fastapi.testclient import TestClient

    return TestClient(test_db["app"], headers=auth_headers(role))
