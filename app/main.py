# -*- coding: utf-8 -*-
"""POST /api/mini/podcast/events - batch ingestion endpoint.

Path: validate (Pydantic 2, max 50) -> cleanse (clamp played_delta_sec to 35,
drop events whose client_ts is more than 7 days from server time) -> enqueue
(async queue; full queue answers 503 and enqueues nothing) -> 202.

Batch validation failures return 422 with body.detail loc ['body','events'].
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine, text

from app import config
from app.cleansing import cleanse_event, is_stale
from app.queue import EventQueue, QueueFull
from app.schema import BatchIn


def _filter_dedup(engine, events: list[dict]) -> list[dict]:
    """Keep only events whose event_id is new globally (dedup table PK).
    Runs in a worker thread; one round-trip per batch (single statement with
    multi-values RETURNING; executemany+RETURNING is not reliable on psycopg)."""
    if not events:
        return []
    ids = [str(e["event_id"]) for e in events]
    values = ", ".join(f"(:e{i})" for i in range(len(ids)))
    stmt = text("INSERT INTO listening_event_dedup (event_id) VALUES "
                + values + " ON CONFLICT (event_id) DO NOTHING RETURNING event_id")
    params = {f"e{i}": eid for i, eid in enumerate(ids)}
    with engine.begin() as conn:
        result = conn.execute(stmt, params)
        fresh_ids = {str(row[0]) for row in result}
    return [e for e in events if str(e["event_id"]) in fresh_ids]


def create_app(dsn: Optional[str] = None,
               queue_maxsize: Optional[int] = None) -> FastAPI:
    dsn = dsn or config.DSN
    maxsize = queue_maxsize if queue_maxsize is not None else config.QUEUE_MAXSIZE

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.queue = EventQueue(dsn, maxsize)
        app.state.dedup_engine = create_engine(dsn, future=True)
        app.state.writer = asyncio.create_task(app.state.queue.writer())
        yield
        app.state.writer.cancel()
        app.state.dedup_engine.dispose()

    app = FastAPI(title="podcast listening events ingestion", lifespan=lifespan)

    @app.post("/api/mini/podcast/events", status_code=202)
    async def ingest(batch: BatchIn, request: Request):
        server_now = datetime.now(timezone.utc)
        queue: EventQueue = request.app.state.queue
        survived_skew, dropped = [], 0
        for raw in batch.events:
            event = raw.model_dump(mode="json")
            if is_stale(raw.client_ts, server_now, config.SKEW_MAX_DAYS):
                dropped += 1
                continue
            survived_skew.append(cleanse_event(event, server_now,
                                               config.PLAYED_DELTA_CLAMP_SEC,
                                               config.SKEW_MAX_DAYS))
        # in-batch dedup first: two events with the same event_id inside one
        # batch keep only the first (the single multi-values RETURNING
        # statement cannot count them itself)
        seen_ids: set[str] = set()
        unique_events = []
        for event in survived_skew:
            if str(event["event_id"]) in seen_ids:
                continue
            seen_ids.add(str(event["event_id"]))
            unique_events.append(event)
        # global server-side dedup on event_id (ticket: 服务端按 event_id 去重):
        # the small non-partitioned dedup table carries the global UNIQUE
        # (event_id) key that a partitioned table cannot; events whose insert
        # returns no row are duplicates and are rejected here. Skew-dropped
        # events do not claim a dedup slot, so a legitimate retry of the same
        # event_id can still be accepted.
        fresh = await asyncio.to_thread(
            _filter_dedup, request.app.state.dedup_engine, unique_events)
        deduped = len(survived_skew) - len(fresh)
        try:
            queue.put(fresh)
        except QueueFull:
            return JSONResponse(
                status_code=503,
                content={"detail": "event queue at capacity; batch rejected, "
                                   "retry with backoff"})
        return JSONResponse(status_code=202, content={
            "accepted": len(fresh),
            "deduped": deduped,
            "dropped_stale": dropped,
            "received": len(batch.events),
        })

    @app.get("/healthz")
    async def healthz(request: Request):
        return {"ok": True, "queue_depth": request.app.state.queue.depth}

    return app
