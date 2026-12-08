# -*- coding: utf-8 -*-
"""create listening_events monthly-partitioned table

Revision ID: 0001_listening_events
Revises:
Create Date: 2026-12-08

The table is PARTITION BY RANGE (client_ts) with monthly partitions plus a
default partition. On a PostgreSQL 16 partitioned table every unique index
must include the partition key, so the deduplication index is
UNIQUE (event_id, client_ts): retries carry the same event_id with the same
client_ts, so under the retry semantics this is equivalent to a global
event_id unique key and ON CONFLICT (event_id, client_ts) DO NOTHING makes
duplicate reports converge to one row.

All unified convention columns id, org_id, site_id, created_at, created_by,
updated_at, deleted_at are present. For this ingestion fact table the
operator/org context columns are nullable; the context middleware fills them
at integration time (documented stub in README.md).
"""
from __future__ import annotations

from alembic import op

revision = "0001_listening_events"
down_revision = None
branch_labels = None
depends_on = None

CREATE_TABLE = """
CREATE TABLE listening_events (
    id                UUID              NOT NULL DEFAULT gen_random_uuid(),
    event_id          UUID              NOT NULL,
    event             VARCHAR(32)       NOT NULL,
    user_id           VARCHAR(64),
    anon_id           VARCHAR(64),
    session_id        VARCHAR(64)       NOT NULL,
    episode_id        VARCHAR(64)       NOT NULL,
    client_ts         TIMESTAMPTZ       NOT NULL,
    page              VARCHAR(128),
    source            VARCHAR(16),
    position_sec      DOUBLE PRECISION,
    played_delta_sec  DOUBLE PRECISION,
    from_sec          DOUBLE PRECISION,
    to_sec            DOUBLE PRECISION,
    duration_sec      DOUBLE PRECISION,
    chapter_id        VARCHAR(64),
    related_episode_id VARCHAR(64),
    slot              VARCHAR(64),
    target_url        TEXT,
    plan              VARCHAR(64),
    org_id            UUID,
    site_id           UUID,
    created_at        TIMESTAMPTZ       NOT NULL DEFAULT now(),
    created_by        UUID,
    updated_at        TIMESTAMPTZ       NOT NULL DEFAULT now(),
    deleted_at        TIMESTAMPTZ,
    CONSTRAINT listening_events_pk PRIMARY KEY (id, client_ts),
    CONSTRAINT listening_events_source_enum CHECK (
        source IN ('list', 'share', 'subscribe', 'related', 'external')),
    CONSTRAINT listening_events_event_enum CHECK (
        event IN ('episode_view', 'play_start', 'heartbeat', 'pause', 'seek',
                  'complete', 'chapter_click', 'related_exposure',
                  'related_click', 'intro_request_click', 'outbound_click',
                  'subscribe_click')),
    CONSTRAINT listening_events_identity CHECK (
        user_id IS NOT NULL OR anon_id IS NOT NULL)
) PARTITION BY RANGE (client_ts)
"""

CREATE_UNIQUE_INDEX = """
CREATE UNIQUE INDEX uq_listening_events_event_client_ts
    ON listening_events (event_id, client_ts)
"""

CREATE_CURRENT_MONTH_PARTITION = """
CREATE TABLE listening_events_2026_12 PARTITION OF listening_events
    FOR VALUES FROM ('2026-12-01') TO ('2027-01-01')
"""

CREATE_NEXT_MONTH_PARTITION = """
CREATE TABLE listening_events_2027_01 PARTITION OF listening_events
    FOR VALUES FROM ('2027-01-01') TO ('2027-02-01')
"""

CREATE_DEFAULT_PARTITION = """
CREATE TABLE listening_events_default PARTITION OF listening_events DEFAULT
"""

DROP_TABLE = "DROP TABLE IF EXISTS listening_events CASCADE"


def upgrade() -> None:
    op.execute(CREATE_TABLE)
    op.execute(CREATE_UNIQUE_INDEX)
    op.execute(CREATE_CURRENT_MONTH_PARTITION)
    op.execute(CREATE_NEXT_MONTH_PARTITION)
    op.execute(CREATE_DEFAULT_PARTITION)


def downgrade() -> None:
    op.execute(DROP_TABLE)
