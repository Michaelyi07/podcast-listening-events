# -*- coding: utf-8 -*-
"""Queue-capacity 503 mapping, writer retry path, and skew boundary tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.queue import EventQueue, QueueFull
from tests.conftest import (event_client, fetch_count, make_event, post_batch)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_queue_put_is_atomic_when_full():
    q = EventQueue("sqlite://", maxsize=5)  # engine unused here; no writer runs
    q.put([{"i": 1}, {"i": 2}, {"i": 3}])
    assert q.depth == 3
    with pytest.raises(QueueFull):
        q.put([{"i": 4} for _ in range(5)])  # 3 + 5 > 5 -> whole batch rejected
    assert q.depth == 3  # nothing partially enqueued


async def test_queue_full_maps_to_503_and_enqueues_nothing():
    async with event_client() as (client, app):
        batch = [make_event() for _ in range(10)]

        def always_full(items):
            raise QueueFull("simulated capacity limit")

        original = app.state.queue.put
        app.state.queue.put = always_full
        try:
            r = await post_batch(client, batch)
        finally:
            app.state.queue.put = original
        assert r.status_code == 503, r.text
        assert "rejected" in r.json()["detail"]
        await app.state.queue.flush()
        assert fetch_count() == 0  # nothing enqueued or written


async def test_writer_retries_transient_insert_failures(monkeypatch):
    async with event_client() as (client, app):
        queue = app.state.queue
        attempts = {"n": 0}
        original_insert = queue._insert_batch

        def flaky_insert(batch):
            attempts["n"] += 1
            if attempts["n"] <= 2:
                raise ConnectionError("simulated transient db failure")
            original_insert(batch)

        monkeypatch.setattr(queue, "_insert_batch", flaky_insert)
        event = make_event()
        r = await post_batch(client, [event])
        assert r.status_code == 202, r.text
        await app.state.queue.flush()
        assert attempts["n"] >= 3  # retried after transient failures
        assert fetch_count(event["event_id"]) == 1


async def test_future_timestamp_beyond_skew_window_dropped():
    async with event_client() as (client, app):
        future = make_event(client_ts=(datetime.now(timezone.utc)
                                       + timedelta(days=9)).isoformat())
        r = await post_batch(client, [future])
        assert r.status_code == 202, r.text
        assert r.json()["dropped_stale"] == 1
        await app.state.queue.flush()
        assert fetch_count(future["event_id"]) == 0


async def test_exactly_seven_days_skew_is_kept():
    async with event_client() as (client, app):
        edge = make_event(client_ts=(datetime.now(timezone.utc)
                                     - timedelta(days=7, seconds=-60)).isoformat())
        r = await post_batch(client, [edge])
        assert r.status_code == 202, r.text
        assert r.json()["dropped_stale"] == 0
        await app.state.queue.flush()
        assert fetch_count(edge["event_id"]) == 1
