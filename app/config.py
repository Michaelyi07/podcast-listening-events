# -*- coding: utf-8 -*-
"""Environment-driven configuration (unified convention: secrets and
configuration are read exclusively from environment variables; every default
is overridable)."""
from __future__ import annotations

import os


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


DSN = os.environ.get("EVENTS_DSN", "postgresql+psycopg://postgres@127.0.0.1:5433/podcast_events")

# Batch size ceiling from the ticket: POST /api/mini/podcast/events accepts at
# most 50 events per batch (env-overridable default 50).
MAX_BATCH_SIZE = _int_env("EVENTS_MAX_BATCH_SIZE", 50)

# heartbeat played_delta_sec clamp (ticket: truncate to 35 seconds).
PLAYED_DELTA_CLAMP_SEC = _int_env("EVENTS_PLAYED_DELTA_CLAMP_SEC", 35)

# client_ts skew discard window (ticket: drop events more than 7 days from
# server time).
SKEW_MAX_DAYS = _int_env("EVENTS_SKEW_MAX_DAYS", 7)

# In-process async queue bound (ticket: writes go through an async queue; a
# Redis-backed queue is the documented integration point).
QUEUE_MAXSIZE = _int_env("EVENTS_QUEUE_MAXSIZE", 10000)

WRITER_BATCH_SIZE = _int_env("EVENTS_WRITER_BATCH_SIZE", 500)
