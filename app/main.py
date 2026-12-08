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

from app import config
from app.cleansing import cleanse_event, is_stale
from app.queue import EventQueue, QueueFull
from app.schema import BatchIn


def create_app(dsn: Optional[str] = None,
               queue_maxsize: Optional[int] = None) -> FastAPI:
    dsn = dsn or config.DSN
    maxsize = queue_maxsize if queue_maxsize is not None else config.QUEUE_MAXSIZE

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.queue = EventQueue(dsn, maxsize)
        app.state.writer = asyncio.create_task(app.state.queue.writer())
        yield
        app.state.writer.cancel()

    app = FastAPI(title="podcast listening events ingestion", lifespan=lifespan)

    @app.post("/api/mini/podcast/events", status_code=202)
    async def ingest(batch: BatchIn, request: Request):
        server_now = datetime.now(timezone.utc)
        queue: EventQueue = request.app.state.queue
        kept, dropped = [], 0
        for raw in batch.events:
            event = raw.model_dump(mode="json")
            if is_stale(raw.client_ts, server_now, config.SKEW_MAX_DAYS):
                dropped += 1
                continue
            kept.append(cleanse_event(event, server_now,
                                      config.PLAYED_DELTA_CLAMP_SEC,
                                      config.SKEW_MAX_DAYS))
        try:
            queue.put(kept)
        except QueueFull:
            return JSONResponse(
                status_code=503,
                content={"detail": "event queue at capacity; batch rejected, "
                                   "retry with backoff"})
        return JSONResponse(status_code=202, content={
            "accepted": len(kept),
            "dropped_stale": dropped,
            "received": len(batch.events),
        })

    @app.get("/healthz")
    async def healthz(request: Request):
        return {"ok": True, "queue_depth": request.app.state.queue.depth}

    return app
