# -*- coding: utf-8 -*-
"""Shared fixtures: fresh PG16 database via real Alembic migration, async
app client with deterministic flush, payload builders."""
from __future__ import annotations

import os
import subprocess
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy

ROOT = Path(__file__).resolve().parents[1]
TEST_DSN = os.environ.get(
    "EVENTS_TEST_DSN",
    "postgresql+psycopg://postgres@127.0.0.1:5433/podcast_events_test")

_engine = None


def get_engine():
    global _engine
    if _engine is None:
        _engine = sqlalchemy.create_engine(TEST_DSN, future=True)
    return _engine


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    """Run the real Alembic migration against the test database (PG16)."""
    env = dict(os.environ, EVENTS_DSN=TEST_DSN)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=str(ROOT), env=env, check=True,
                   capture_output=True, text=True)
    yield
    subprocess.run([sys.executable, "-m", "alembic", "downgrade", "base"],
                   cwd=str(ROOT), env=env, check=True,
                   capture_output=True, text=True)


@pytest.fixture(autouse=True)
def clean_table():
    with get_engine().begin() as conn:
        conn.execute(sqlalchemy.text("TRUNCATE listening_events"))
    yield


@asynccontextmanager
async def event_client():
    """App with lifespan running (ASGITransport does not run it)."""
    from app.main import create_app
    from httpx import ASGITransport, AsyncClient

    application = create_app(dsn=TEST_DSN, queue_maxsize=10000)
    async with application.router.lifespan_context(application):
        transport = ASGITransport(app=application)
        async with AsyncClient(transport=transport,
                               base_url="http://test") as client:
            yield client, application


async def post_batch(client, events):
    return await client.post("/api/mini/podcast/events", json={"events": events})


def make_event(**overrides) -> dict:
    """A valid heartbeat payload; overrides replace/extend fields."""
    event = {
        "event": "heartbeat",
        "event_id": str(uuid4()),
        "session_id": str(uuid4()),
        "episode_id": "ep-012",
        "client_ts": datetime.now(timezone.utc).isoformat(),
        "page": "pages/episode/detail",
        "source": "list",
        "anon_id": "anon-" + uuid4().hex[:12],
        "position_sec": 120,
        "played_delta_sec": 30,
    }
    event.update(overrides)
    return event


def fetch_all(sql: str, params: dict | None = None):
    with get_engine().connect() as conn:
        result = conn.execute(sqlalchemy.text(sql), params or {})
        return [dict(r._mapping) for r in result]


def fetch_count(event_id: str | None = None) -> int:
    if event_id:
        rows = fetch_all(
            "SELECT COUNT(*) AS n FROM listening_events WHERE event_id = :e",
            {"e": event_id})
    else:
        rows = fetch_all("SELECT COUNT(*) AS n FROM listening_events")
    return rows[0]["n"]
