# -*- coding: utf-8 -*-
"""Request/response schemas (Pydantic 2).

- Batch ceiling: 51+ events -> 422 from validation (no rows queued).
- Identity: user_id (logged-in) or anon_id (locally generated for visitors);
  openid is never used and is rejected as an unknown extra field
  (extra="forbid").
- source enum: list / share / subscribe / related / external.
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import config

SOURCE_VALUES = ("list", "share", "subscribe", "related", "external")

EVENT_TYPE_VALUES = (
    "episode_view", "play_start", "heartbeat", "pause", "seek", "complete",
    "chapter_click", "related_exposure", "related_click", "intro_request_click",
    "outbound_click", "subscribe_click",
)


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event: Literal[EVENT_TYPE_VALUES]  # type: ignore[valid-type]
    event_id: UUID  # client-generated dedup key
    session_id: str = Field(min_length=1, max_length=64)
    episode_id: str = Field(min_length=1, max_length=64)
    client_ts: datetime
    page: str = Field(min_length=1, max_length=128)
    source: Literal[SOURCE_VALUES]  # type: ignore[valid-type]
    user_id: Optional[str] = Field(default=None, max_length=64)
    anon_id: Optional[str] = Field(default=None, max_length=64)
    position_sec: Optional[float] = None
    played_delta_sec: Optional[float] = None
    from_sec: Optional[float] = None
    to_sec: Optional[float] = None
    duration_sec: Optional[float] = None
    chapter_id: Optional[str] = Field(default=None, max_length=64)
    related_episode_id: Optional[str] = Field(default=None, max_length=64)
    slot: Optional[str] = Field(default=None, max_length=64)
    target_url: Optional[str] = Field(default=None, max_length=512)
    plan: Optional[str] = Field(default=None, max_length=64)

    @model_validator(mode="after")
    def _target_url_protocol(self) -> "EventIn":
        if self.target_url is not None and not self.target_url.startswith(
                ("http://", "https://")):
            raise ValueError("target_url must be an absolute http(s) URL")
        return self

    @model_validator(mode="after")
    def _identity_present(self) -> "EventIn":
        if not self.user_id and not self.anon_id:
            raise ValueError(
                "user_id or anon_id is required; visitors must use a locally "
                "generated anon_id (openid is never used)")
        return self


class BatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # ceiling from the ticket (50), env-overridable via EVENTS_MAX_BATCH_SIZE
    events: list[EventIn] = Field(min_length=1, max_length=config.MAX_BATCH_SIZE)
