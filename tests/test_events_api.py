# -*- coding: utf-8 -*-
"""AC tests, verbatim from the ticket acceptance criteria."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from tests.conftest import (event_client, fetch_all, fetch_count, make_event,
                            post_batch)

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


# --- AC1: 同一 event_id 上报两次只入库一条（有测试） ---
async def test_ac1_duplicate_event_id_stores_one_row():
    async with event_client() as (client, app):
        event = make_event()
        r1 = await post_batch(client, [event])
        assert r1.status_code == 202, r1.text
        r2 = await post_batch(client, [event])
        assert r2.status_code == 202, r2.text
        await app.state.queue.flush()
        assert fetch_count(event["event_id"]) == 1
        rows = fetch_all("SELECT * FROM listening_events WHERE event_id = :e",
                         {"e": event["event_id"]})
        assert len(rows) == 1


# AC1 companion: a duplicate inside the same batch converges to one row AND
# the other event in the batch is still stored. This distinguishes
# "ON CONFLICT DO NOTHING" from "constraint violation rolls the batch back"
# (mutation check: removing DO NOTHING turns this test red).
async def test_ac1_in_batch_duplicate_keeps_other_events():
    async with event_client() as (client, app):
        dup = make_event()
        other = make_event()
        r = await post_batch(client, [dup, dict(dup), other])
        assert r.status_code == 202, r.text
        assert r.json()["accepted"] == 2
        assert r.json()["deduped"] == 1
        await app.state.queue.flush()
        assert fetch_count(dup["event_id"]) == 1
        assert fetch_count(other["event_id"]) == 1
        assert fetch_count() == 2


# AC1 boundary (bid promise): a duplicate with a different payload never
# overwrites the first stored row (same event_id, same client_ts = retry).
async def test_ac1_duplicate_with_different_payload_keeps_first():
    async with event_client() as (client, app):
        event = make_event(played_delta_sec=30)
        retry = dict(event)
        retry["played_delta_sec"] = 45  # a conflicting second report
        r1 = await post_batch(client, [event])
        r2 = await post_batch(client, [retry])
        assert r1.status_code == 202 and r2.status_code == 202
        await app.state.queue.flush()
        rows = fetch_all(
            "SELECT played_delta_sec FROM listening_events "
            "WHERE event_id = :e", {"e": event["event_id"]})
        assert len(rows) == 1
        assert rows[0]["played_delta_sec"] == 30.0  # first row wins


# AC1: retry with a regenerated client_ts (clock drift / client regenerates
# the timestamp on retry) still deduplicates globally on event_id.
async def test_ac1_retry_with_regenerated_client_ts_stores_one_row():
    async with event_client() as (client, app):
        event = make_event()
        retry = dict(event)
        retry["client_ts"] = (datetime.now(timezone.utc)
                              + timedelta(seconds=3)).isoformat()
        r1 = await post_batch(client, [event])
        r2 = await post_batch(client, [retry])
        assert r1.status_code == 202 and r2.status_code == 202
        assert r2.json()["deduped"] == 1  # second report rejected as duplicate
        await app.state.queue.flush()
        rows = fetch_all("SELECT * FROM listening_events WHERE event_id = :e",
                         {"e": event["event_id"]})
        assert len(rows) == 1


# In-batch duplicate with different client_ts also converges to one row.
async def test_ac1_in_batch_duplicate_with_shifted_ts_stores_one_row():
    async with event_client() as (client, app):
        event = make_event()
        shifted = dict(event)
        shifted["client_ts"] = (datetime.now(timezone.utc)
                                + timedelta(seconds=1)).isoformat()
        other = make_event()
        r = await post_batch(client, [event, shifted, other])
        assert r.status_code == 202, r.text
        assert r.json()["deduped"] == 1
        await app.state.queue.flush()
        assert fetch_count(event["event_id"]) == 1
        assert fetch_count(other["event_id"]) == 1
        assert fetch_count() == 2


# --- AC2: played_delta_sec=120 的心跳入库后为 35（有测试） ---
async def test_ac2_played_delta_sec_120_stored_as_35():
    async with event_client() as (client, app):
        events = [
            make_event(played_delta_sec=120),
            make_event(played_delta_sec=20),
            make_event(played_delta_sec=-5),
        ]
        r = await post_batch(client, events)
        assert r.status_code == 202, r.text
        await app.state.queue.flush()
        rows = fetch_all(
            "SELECT played_delta_sec FROM listening_events "
            "ORDER BY played_delta_sec")
        assert len(rows) == 3
        assert [r["played_delta_sec"] for r in rows] == [0.0, 20.0, 35.0]


async def test_ac2_missing_played_delta_stored_as_0():
    async with event_client() as (client, app):
        event = make_event()
        del event["played_delta_sec"]
        r = await post_batch(client, [event])
        assert r.status_code == 202, r.text
        await app.state.queue.flush()
        rows = fetch_all("SELECT played_delta_sec FROM listening_events")
        assert rows[0]["played_delta_sec"] == 0.0


# --- AC3: 一批 51 条事件返回 422（有测试） ---
async def test_ac3_batch_of_51_returns_422_and_nothing_queued():
    async with event_client() as (client, app):
        batch = [make_event() for _ in range(51)]
        r = await post_batch(client, batch)
        assert r.status_code == 422, r.text
        detail = r.json()["detail"]
        assert any(item["loc"][:2] == ["body", "events"] for item in detail)
        await app.state.queue.flush()
        assert fetch_count() == 0  # nothing queued or written


async def test_ac3_batch_of_exactly_50_accepted():
    async with event_client() as (client, app):
        batch = [make_event() for _ in range(50)]
        r = await post_batch(client, batch)
        assert r.status_code == 202, r.text
        assert r.json()["received"] == 50
        await app.state.queue.flush()
        assert fetch_count() == 50


async def test_ac3_empty_batch_returns_422():
    async with event_client() as (client, app):
        r = await post_batch(client, [])
        assert r.status_code == 422, r.text
        await app.state.queue.flush()
        assert fetch_count() == 0


# --- AC4: 埋点字典覆盖全部 12 种事件（dictionary test in test_dictionary.py） ---

# --- time-skew discard: client_ts 与服务器时间相差超过 7 天的事件被丢弃 ---
async def test_stale_event_dropped():
    async with event_client() as (client, app):
        stale = make_event(client_ts=(datetime.now(timezone.utc)
                                      - timedelta(days=8)).isoformat())
        fresh = make_event(client_ts=(datetime.now(timezone.utc)
                                      - timedelta(days=1)).isoformat())
        r = await post_batch(client, [stale, fresh])
        assert r.status_code == 202, r.text
        body = r.json()
        assert body["dropped_stale"] == 1
        assert body["accepted"] == 1
        await app.state.queue.flush()
        assert fetch_count(stale["event_id"]) == 0
        assert fetch_count(fresh["event_id"]) == 1


# --- identity: user_id 或 anon_id 至少其一；openid 被拒 ---
async def test_identity_required_neither_user_nor_anon_rejected():
    async with event_client() as (client, app):
        event = make_event()
        del event["anon_id"]
        r = await post_batch(client, [event])
        assert r.status_code == 422, r.text
        await app.state.queue.flush()
        assert fetch_count() == 0


async def test_openid_extra_field_rejected():
    async with event_client() as (client, app):
        event = make_event(openid="should-not-be-here")
        r = await post_batch(client, [event])
        assert r.status_code == 422, r.text
        await app.state.queue.flush()
        assert fetch_count() == 0


async def test_logged_in_user_without_anon_id_accepted():
    async with event_client() as (client, app):
        event = make_event(user_id="user-001")
        del event["anon_id"]
        r = await post_batch(client, [event])
        assert r.status_code == 202, r.text
        await app.state.queue.flush()
        rows = fetch_all("SELECT user_id, anon_id FROM listening_events")
        assert rows[0]["user_id"] == "user-001"
        assert rows[0]["anon_id"] is None


# --- monthly partitioning: rows route to per-month partitions (DB-level:
# API-path future timestamps are correctly rejected by the skew rule, so the
# partition routing check writes directly through the migrated table) ---
async def test_partition_routing_across_months():
    from tests.conftest import get_engine
    import sqlalchemy
    stmt = sqlalchemy.text("""
        INSERT INTO listening_events
            (event_id, event, anon_id, session_id, episode_id, client_ts,
             page, source, played_delta_sec)
        VALUES
            (:eid, 'heartbeat', 'anon-x', 's1', 'ep-012', :ts, 'p', 'list', 10)
    """)
    with get_engine().begin() as conn:
        conn.execute(stmt, {"eid": str(uuid4()),
                            "ts": datetime(2026, 12, 15, 12, 0, 0,
                                           tzinfo=timezone.utc)})
        conn.execute(stmt, {"eid": str(uuid4()),
                            "ts": datetime(2027, 1, 15, 12, 0, 0,
                                           tzinfo=timezone.utc)})
    rows = fetch_all(
        "SELECT client_ts, tableoid::regclass AS partition_name "
        "FROM listening_events ORDER BY client_ts")
    assert len(rows) == 2
    assert rows[0]["partition_name"] == "listening_events_2026_12"
    assert rows[1]["partition_name"] == "listening_events_2027_01"


# --- source enum validation ---
async def test_source_outside_enum_rejected():
    async with event_client() as (client, app):
        event = make_event(source="homepage")
        r = await post_batch(client, [event])
        assert r.status_code == 422, r.text


# --- target_url validation: length cap + http(s) protocol only ---
async def test_target_url_oversized_rejected():
    async with event_client() as (client, app):
        event = make_event(event="outbound_click",
                           target_url="https://example.com/" + "a" * 600)
        r = await post_batch(client, [event])
        assert r.status_code == 422, r.text
        await app.state.queue.flush()
        assert fetch_count() == 0


async def test_target_url_non_http_scheme_rejected():
    async with event_client() as (client, app):
        event = make_event(event="outbound_click", target_url="javascript:alert(1)")
        r = await post_batch(client, [event])
        assert r.status_code == 422, r.text
        await app.state.queue.flush()
        assert fetch_count() == 0


async def test_target_url_https_accepted_and_stored():
    async with event_client() as (client, app):
        event = make_event(event="outbound_click",
                           target_url="https://example.com/guest")
        r = await post_batch(client, [event])
        assert r.status_code == 202, r.text
        await app.state.queue.flush()
        rows = fetch_all("SELECT target_url FROM listening_events")
        assert rows[0]["target_url"] == "https://example.com/guest"
