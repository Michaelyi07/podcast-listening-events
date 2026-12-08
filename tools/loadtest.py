# -*- coding: utf-8 -*-
"""Ingestion-path latency measurement (P95).

Measures the POST /api/mini/podcast/events ingestion path (validation ->
cleansing -> enqueue -> response) over the ASGI interface, n batches of 50
events. Database writes happen asynchronously in the writer task and are
explicitly excluded from the latency budget (ticket: the API answers after
enqueueing; P95 under 100 ms refers to the endpoint path).

Usage: python tools/loadtest.py [n_batches]
Writes results/p95_result.json.
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient

from app.main import create_app

LOADTEST_DSN = os.environ.get(
    "EVENTS_LOADTEST_DSN",
    os.environ.get("EVENTS_DSN",
                   "postgresql+psycopg://postgres@127.0.0.1:5433/podcast_events_test"))


def make_event() -> dict:
    now = datetime.now(timezone.utc)
    return {
        "event": "heartbeat",
        "event_id": str(uuid4()),
        "session_id": str(uuid4()),
        "episode_id": "ep-012",
        "client_ts": now.isoformat(),
        "page": "pages/episode/detail",
        "source": "list",
        "anon_id": "anon-" + uuid4().hex[:12],
        "position_sec": 120,
        "played_delta_sec": 30,
    }


async def main(n_batches: int = 200) -> None:
    application = create_app(dsn=LOADTEST_DSN, queue_maxsize=1_000_000)
    async with application.router.lifespan_context(application):
        # run the writer so the queue does not fill up during the run
        writer = asyncio.create_task(application.state.queue.writer())
        transport = ASGITransport(app=application)
        latencies: list[float] = []
        status_counts: dict[int, int] = {}
        async with AsyncClient(transport=transport,
                               base_url="http://test") as client:
            for _ in range(n_batches):
                batch = [make_event() for _ in range(50)]
                t0 = time.perf_counter()
                r = await client.post("/api/mini/podcast/events",
                                      json={"events": batch})
                dt_ms = (time.perf_counter() - t0) * 1000.0
                latencies.append(dt_ms)
                status_counts[r.status_code] = status_counts.get(r.status_code, 0) + 1
        await application.state.queue.flush()  # drain all events into PG
        writer.cancel()
        latencies.sort()

        def pct(p: float) -> float:
            idx = min(len(latencies) - 1, max(0, round(p * (len(latencies) - 1))))
            return round(latencies[idx], 3)

        result = {
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "path": "POST /api/mini/podcast/events",
            "measurement": "ASGI ingestion path (validation + cleansing + "
                           "enqueue + response); async DB writes excluded",
            "n_batches": n_batches,
            "events_per_batch": 50,
            "status_counts": status_counts,
            "p50_ms": pct(0.50),
            "p95_ms": pct(0.95),
            "p99_ms": pct(0.99),
            "max_ms": round(latencies[-1], 3),
            "mean_ms": round(statistics.fmean(latencies), 3),
            "threshold_ms": 100.0,
            "p95_pass": pct(0.95) < 100.0,
        }
        out = Path(__file__).resolve().parents[1] / "results" / "p95_result.json"
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    from datetime import datetime, timezone
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    asyncio.run(main(n))
