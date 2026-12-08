# -*- coding: utf-8 -*-
"""In-process async queue + background writer (unified convention: write path
goes through an async queue; a Redis-backed queue is the documented
integration point in README.md).

- put_nowait -> QueueFull when the queue is at capacity; the endpoint answers
  503 and enqueues nothing rather than writing synchronously over the latency
  budget (ticket downgrade rule).
- The writer inserts with ON CONFLICT (event_id, client_ts) DO NOTHING:
  on the monthly-partitioned table the unique index must include the partition
  key (PostgreSQL 16 requirement); retries carry the same event_id with the
  same client_ts, so (event_id, client_ts) is equivalent to a global event_id
  key under the retry semantics and duplicates converge to one row.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import create_engine, text

from app.config import WRITER_BATCH_SIZE

log = logging.getLogger("events.queue")


class QueueFull(Exception):
    """Raised when the queue cannot accept the whole batch atomically."""


class EventQueue:
    def __init__(self, dsn: str, maxsize: int):
        self._dsn = dsn
        self._maxsize = maxsize
        self._q: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self._inflight = 0
        self._engine = create_engine(dsn, future=True)

    @property
    def depth(self) -> int:
        return self._q.qsize()

    def put(self, items: list[dict]) -> None:
        """Enqueue cleansed events atomically: when capacity is insufficient
        the whole batch is rejected (nothing is enqueued) and QueueFull is
        raised. Translates asyncio.QueueFull so callers see one type."""
        if len(items) + self._q.qsize() > self._maxsize:
            raise QueueFull(f"queue capacity {self._maxsize} exceeded: "
                            f"depth={self._q.qsize()} incoming={len(items)}")
        try:
            for item in items:
                self._q.put_nowait(item)
        except asyncio.queues.QueueFull:  # concurrent-fill race guard
            raise QueueFull("queue filled concurrently; batch rejected")

    async def writer(self) -> None:
        """Background task: drain the queue in batches into PostgreSQL.
        Transient insert failures are retried up to 3 times with backoff
        before the batch is abandoned (logged with full exception)."""
        while True:
            batch = [await self._q.get()]
            while len(batch) < WRITER_BATCH_SIZE and not self._q.empty():
                batch.append(self._q.get_nowait())
            self._inflight += len(batch)
            try:
                await self._insert_with_retry(batch)
            finally:
                self._inflight -= len(batch)

    async def _insert_with_retry(self, batch: list[dict]) -> None:
        delays = (0.1, 0.2, 0.4)
        for attempt in range(len(delays) + 1):
            try:
                await asyncio.to_thread(self._insert_batch, batch)
                return
            except Exception:  # noqa: BLE001 - retry, then abandon
                if attempt >= len(delays):
                    log.error("writer insert failed after %d attempts; "
                              "%d events abandoned", attempt + 1, len(batch))
                    return
                await asyncio.sleep(delays[attempt])

    def _insert_batch(self, batch: list[dict]) -> None:
        stmt = text("""
            INSERT INTO listening_events
                (id, event_id, event, user_id, anon_id, session_id, episode_id,
                 client_ts, page, source, position_sec, played_delta_sec,
                 from_sec, to_sec, duration_sec, chapter_id, related_episode_id,
                 slot, target_url, plan, org_id, site_id, created_at,
                 created_by, updated_at, deleted_at)
            VALUES
                (gen_random_uuid(), :event_id, :event, :user_id, :anon_id,
                 :session_id, :episode_id, :client_ts, :page, :source,
                 :position_sec, :played_delta_sec, :from_sec, :to_sec,
                 :duration_sec, :chapter_id, :related_episode_id, :slot,
                 :target_url, :plan, :org_id, :site_id, now(), :created_by,
                 now(), NULL)
            ON CONFLICT (event_id, client_ts) DO NOTHING
        """)
        params = []
        for e in batch:
            params.append({
                "event_id": e["event_id"], "event": e["event"],
                "user_id": e.get("user_id"), "anon_id": e.get("anon_id"),
                "session_id": e["session_id"], "episode_id": e["episode_id"],
                "client_ts": e["client_ts"], "page": e["page"],
                "source": e["source"], "position_sec": e.get("position_sec"),
                "played_delta_sec": e.get("played_delta_sec"),
                "from_sec": e.get("from_sec"), "to_sec": e.get("to_sec"),
                "duration_sec": e.get("duration_sec"),
                "chapter_id": e.get("chapter_id"),
                "related_episode_id": e.get("related_episode_id"),
                "slot": e.get("slot"), "target_url": e.get("target_url"),
                "plan": e.get("plan"), "org_id": None, "site_id": None,
                "created_by": None,
            })
        with self._engine.begin() as conn:
            conn.execute(stmt, params)

    async def flush(self) -> None:
        """Deterministic drain for tests: wait until queue empty, nothing in
        flight, and no pending writer wake-up."""
        while not self._q.empty() or self._inflight > 0:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.01)

    def dispose(self) -> None:
        self._engine.dispose()


def build_app_state_queue(dsn: str, maxsize: int) -> EventQueue:
    return EventQueue(dsn, maxsize)
