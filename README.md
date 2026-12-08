# Podcast Listening Event Tracking & Batch Ingestion (S6-POD-039)

埋点规范（12 种事件）+ 批量上报接口 POST /api/mini/podcast/events + 按月分区
listening_events 表 + 去重/清洗 + 异步写入 + pytest 覆盖全部 4 条验收标准 +
P95 实测。

## Repository layout

- dictionary/PODCAST_TRACKING_DICTIONARY.md - 12-event tracking dictionary
  (event, trigger timing, fields, example JSON), rendered from the single
  source app/dictionary.py by build_dictionary.py
- app/schema.py - Pydantic 2 request models: batch ceiling 50
  (51+ -> 422), user_id or anon_id required (never openid, extra="forbid"),
  source enum list/share/subscribe/related/external, target_url capped at
  512 chars and restricted to absolute http(s) URLs
- app/main.py - FastAPI endpoint: validate -> cleanse (clamp played_delta_sec
  to 35, drop events whose client_ts is more than 7 days from server time) ->
  enqueue -> 202 {accepted, dropped_stale, received}; full queue answers 503
- app/queue.py - in-process async queue + background writer,
  ON CONFLICT (event_id, client_ts) DO NOTHING
- app/cleansing.py - clamp + skew rules
- alembic/versions/0001_listening_events.py - real Alembic migration:
  listening_events PARTITION BY RANGE (client_ts), monthly partitions plus a
  default partition, UNIQUE (event_id, client_ts)
- tests/ - pytest covering all 4 acceptance criteria and boundaries
- tools/loadtest.py - ingestion-path P95 measurement -> results/p95_result.json
- VERIFICATION.md - raw commands and outputs with environment and versions

## Run and test

Python 3.11+; PostgreSQL 16 reachable through EVENTS_DSN.

    python -m venv .venv
    pip install -r requirements.txt
    python build_dictionary.py                    # rebuild the dictionary md
    python -m alembic upgrade head                # real migration (needs EVENTS_DSN)
    python -m pytest tests/ -v                    # EVENTS_TEST_DSN defaults to a test db
    python tools/loadtest.py 200                  # P95 measurement

Environment variables (all optional, defaults shown): EVENTS_DSN,
EVENTS_MAX_BATCH_SIZE=50, EVENTS_PLAYED_DELTA_CLAMP_SEC=35,
EVENTS_SKEW_MAX_DAYS=7, EVENTS_QUEUE_MAXSIZE=10000, EVENTS_WRITER_BATCH_SIZE=500.

## Deduplication on a partitioned table (design note)

PostgreSQL 16 requires every unique index on a partitioned table to include
the partition key, so a global UNIQUE (event_id) cannot live on the
partitioned listening_events table itself. Global server-side deduplication
(服务端按 event_id 去重) is enforced by the small non-partitioned table
listening_event_dedup (event_id PRIMARY KEY): the endpoint inserts the
batch's event_ids with ON CONFLICT (event_id) DO NOTHING RETURNING and only
events whose insert returns a row are accepted; duplicates (including retries
whose client_ts changed) are rejected at the endpoint and never reach the
queue. The composite UNIQUE (event_id, client_ts) on listening_events remains
as a per-partition safety net behind the endpoint-level gate. Dedup is
checked after the 7-day skew filter, so a legitimate retry of an event_id
whose first attempt was skew-dropped is still accepted. Retention: the dedup
table can be pruned on a schedule older than the 7-day skew window (a dedup
row only guards the skew horizon; pruning is an ops scheduler task for the
core team and intentionally out of this ticket's scope).

## Integration points (stubs)

Per the unified conventions, dependencies on other tickets are stubs first;
replace by configuration when the owning tickets land:

| stub | owning integration |
|---|---|
| in-process asyncio queue | Redis-backed queue for multi-process deployments (same put/writer interface) |
| org_id / site_id / created_by = NULL on rows | context middleware fills them from the authenticated session at integration time |
| user_id passthrough | member identity service (login state), never openid |
| episode_id / chapter_id / related_episode_id | podcast content service |
| monthly partition creation | scheduler creates the next month's partition in advance (2026-12 and 2027-01 pre-created; default partition catches the rest) |

## Acceptance criteria -> tests

1. 同一 event_id 上报两次只入库一条（有测试） -> tests/test_events_api.py::
   test_ac1_duplicate_event_id_stores_one_row (+ in-batch duplicate and
   different-payload duplicate tests)
2. played_delta_sec=120 的心跳入库后为 35（有测试） ->
   test_ac2_played_delta_sec_120_stored_as_35 (+ 20/missing/negative cases)
3. 一批 51 条事件返回 422（有测试） ->
   test_ac3_batch_of_51_returns_422_and_nothing_queued (+ exactly-50 accepted,
   empty batch 422)
4. 埋点字典覆盖全部 12 种事件，每种都有字段说明与示例 JSON ->
   tests/test_dictionary.py (12 verbatim rows, parseable example JSON,
   heartbeat carries position_sec and played_delta_sec, no openid field)

P95: tools/loadtest.py, ASGI ingestion path, 200 batches x 50 events;
threshold 100 ms (see results/p95_result.json and VERIFICATION.md).

## Data and confidentiality

Only fictional test data is used; no real personal or company information and
no client name appears anywhere in the deliverables. Visitors are identified
by a locally generated anon_id; openid is never used and is rejected as an
unknown field.
