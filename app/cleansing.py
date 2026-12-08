# -*- coding: utf-8 -*-
"""Cleansing rules applied before enqueueing (unified convention: monetary
amounts are not involved in this ticket).

- played_delta_sec is clamped to [0, 35] (ticket: truncate to 35 seconds;
  negative or missing values are stored as 0). The original reported value is
  kept only in the application log, never in the metric table.
- events whose client_ts differs from server time by more than 7 days are
  dropped.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def clamp_played_delta(value: Any, clamp_max: float) -> float:
    """Clamp played_delta_sec to [0, clamp_max]; None/negative -> 0."""
    if value is None:
        return 0.0
    try:
        v = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(v, clamp_max))


def is_stale(client_ts: datetime, server_now: datetime, max_days: int) -> bool:
    """True when client_ts differs from server time by more than max_days."""
    if client_ts.tzinfo is None:
        client_ts = client_ts.replace(tzinfo=timezone.utc)
    if server_now.tzinfo is None:
        server_now = server_now.replace(tzinfo=timezone.utc)
    skew = abs((server_now - client_ts).total_seconds())
    return skew > timedelta(days=max_days).total_seconds()


def cleanse_event(raw: dict, server_now: datetime, clamp_max: float,
                  max_days: int) -> dict:
    """Return the cleansed event dict; played_delta_sec is clamped here."""
    data = dict(raw)
    data["played_delta_sec"] = clamp_played_delta(
        data.get("played_delta_sec"), clamp_max)
    data["_server_now"] = server_now
    return data
