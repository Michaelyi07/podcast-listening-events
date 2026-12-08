# -*- coding: utf-8 -*-
"""add global event_id dedup table

Revision ID: 0002_event_dedup
Revises: 0001_listening_events
Create Date: 2026-12-08

PostgreSQL 16 requires every unique index on a partitioned table to include
the partition key, so the partitioned listening_events table cannot carry a
global UNIQUE (event_id). Global server-side deduplication ("服务端按 event_id
去重") is enforced by this small non-partitioned dedup table: the endpoint
inserts event_ids with ON CONFLICT (event_id) DO NOTHING RETURNING, and only
events whose insert returned a row are accepted. The composite unique index on
listening_events remains as a per-partition safety net.
"""
from __future__ import annotations

from alembic import op

revision = "0002_event_dedup"
down_revision = "0001_listening_events"
branch_labels = None
depends_on = None

CREATE_DEDUP = """
CREATE TABLE listening_event_dedup (
    event_id UUID PRIMARY KEY,
    seen_at  TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

DROP_DEDUP = "DROP TABLE IF EXISTS listening_event_dedup"


def upgrade() -> None:
    op.execute(CREATE_DEDUP)


def downgrade() -> None:
    op.execute(DROP_DEDUP)
