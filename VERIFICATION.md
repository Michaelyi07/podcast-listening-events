# Verification Record (S6-POD-039)

All commands below were actually run from the repository root on 2026-12-08;
every output block is copied verbatim from the captured raw output shipped in
verification_raw/ (alembic_upgrade.txt, pytest_output.txt, loadtest_stdout.txt,
psql_partitions.txt). Capture order: fresh database -> alembic upgrade head ->
pytest -v (downgrades at session end) -> alembic upgrade head again ->
loadtest 200 batches -> psql partition/count check.

## Environment and versions (measured at run time)

- OS: Windows (win32)
- Python: 3.13.14 (isolated virtual environment; `python` below refers to that interpreter)
- pytest 9.2.0, anyio 4.16.0, pluggy 1.7.0
- fastapi 0.165.2, Pydantic 2.14.4, SQLAlchemy 2.1.10, Alembic 1.20.1, psycopg 3 (binary)
- PostgreSQL: 16.9 server at 127.0.0.1:5433; test database `podcast_events_test` created fresh for the run

## 1. Real Alembic migration on PostgreSQL 16

Command (fresh empty database created first):

    psql -h 127.0.0.1 -p 5433 -U postgres -c "CREATE DATABASE podcast_events_test"
    python -m alembic upgrade head      (EVENTS_DSN=postgresql+psycopg://postgres@127.0.0.1:5433/podcast_events_test)

Output (verbatim, from verification_raw/alembic_upgrade.txt):

```
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001_listening_events, create listening_events monthly-partitioned table
```

The migration creates listening_events PARTITION BY RANGE (client_ts) with
UNIQUE (event_id, client_ts), the 2026-12 and 2027-01 monthly partitions and a
default partition (see section 4 for the \d+ output).

## 2. Test suite (pytest, real PG16 database behind the API)

Command:

    python -m pytest tests/ -v        (EVENTS_TEST_DSN=.../podcast_events_test)

Exit code 0. Raw output (verbatim, from verification_raw/pytest_output.txt):

```
============================= test session starts =============================
platform win32 -- Python 3.13.14, pytest-9.2.0, pluggy-1.7.0 -- <venv-python>
cachedir: .pytest_cache
rootdir: <repo-root>
configfile: pytest.ini
plugins: anyio-4.16.0
collecting ... collected 24 items

tests/test_dictionary.py::test_dictionary_covers_all_12_events[asyncio] PASSED [  4%]
tests/test_dictionary.py::test_dictionary_examples_parse_and_carry_required_fields[asyncio] PASSED [  8%]
tests/test_dictionary.py::test_dictionary_heartbeat_row_carries_position_and_delta[asyncio] PASSED [ 12%]
tests/test_dictionary.py::test_dictionary_no_openid_anywhere[asyncio] PASSED [ 16%]
tests/test_dictionary.py::test_dictionary_seek_and_complete_fields[asyncio] PASSED [ 20%]
tests/test_events_api.py::test_ac1_duplicate_event_id_stores_one_row PASSED [ 25%]
tests/test_events_api.py::test_ac1_in_batch_duplicate_keeps_other_events PASSED [ 29%]
tests/test_events_api.py::test_ac1_duplicate_with_different_payload_keeps_first PASSED [ 33%]
tests/test_events_api.py::test_ac2_played_delta_sec_120_stored_as_35 PASSED [ 37%]
tests/test_events_api.py::test_ac2_missing_played_delta_stored_as_0 PASSED [ 41%]
tests/test_events_api.py::test_ac3_batch_of_51_returns_422_and_nothing_queued PASSED [ 45%]
tests/test_events_api.py::test_ac3_batch_of_exactly_50_accepted PASSED [ 50%]
tests/test_events_api.py::test_ac3_empty_batch_returns_422 PASSED [ 54%]
tests/test_events_api.py::test_stale_event_dropped PASSED [ 58%]
tests/test_events_api.py::test_identity_required_neither_user_nor_anon_rejected PASSED [ 62%]
tests/test_events_api.py::test_openid_extra_field_rejected PASSED [ 66%]
tests/test_events_api.py::test_logged_in_user_without_anon_id_accepted PASSED [ 70%]
tests/test_events_api.py::test_partition_routing_across_months PASSED [ 75%]
tests/test_events_api.py::test_source_outside_enum_rejected PASSED [ 79%]
tests/test_queue_and_boundaries.py::test_queue_put_is_atomic_when_full PASSED [ 83%]
tests/test_queue_and_boundaries.py::test_queue_full_maps_to_503_and_enqueues_nothing PASSED [ 87%]
tests/test_queue_and_boundaries.py::test_writer_retries_transient_insert_failures PASSED [ 91%]
tests/test_queue_and_boundaries.py::test_future_timestamp_beyond_skew_window_dropped PASSED [ 95%]
tests/test_queue_and_boundaries.py::test_exactly_seven_days_skew_is_kept PASSED [100%]

============================== 24 passed in 10.91s ==============================
```

Mutation checks performed during development: (a) removing the ON CONFLICT
(event_id, client_ts) DO NOTHING clause from app/queue.py makes the three AC1
tests fail; (b) breaking the QueueFull translation in app/queue.py (letting
asyncio.QueueFull escape the endpoint) makes the 503-mapping test fail with
HTTP 500. Both clauses were restored and the suite re-run green.

## 3. P95 ingestion latency

Command (after re-applying the migration so the writer has a table):

    python -m alembic upgrade head
    python tools/loadtest.py 200

results/p95_result.json (verbatim copy):

```
{
  "measured_at": "2026-12-08T12:41:59.044045+00:00",
  "path": "POST /api/mini/podcast/events",
  "measurement": "ASGI ingestion path (validation + cleansing + enqueue + response); async DB writes excluded",
  "n_batches": 200,
  "events_per_batch": 50,
  "status_counts": {"202": 200},
  "p50_ms": 3.284,
  "p95_ms": 6.096,
  "p99_ms": 6.475,
  "max_ms": 6.733,
  "mean_ms": 3.849,
  "threshold_ms": 100.0,
  "p95_pass": true
}
```

(The full captured stdout of the same run is shipped in
verification_raw/loadtest_stdout.txt; after the run, every event reached the
database: SELECT COUNT(*) FROM listening_events returned 10000 = 200 batches
x 50 events, shown in verification_raw/psql_partitions.txt.)

## 4. Partitioned table structure (psql \d+ listening_events)

Command:

    psql -h 127.0.0.1 -p 5433 -U postgres -d podcast_events_test -c "\d+ listening_events"

Key lines (verbatim, full output in verification_raw/psql_partitions.txt; all
26 columns listed there, including the unified convention columns id, org_id,
site_id, created_at, created_by, updated_at, deleted_at):

```
Partition key: RANGE (client_ts)
Indexes:
    "listening_events_pk" PRIMARY KEY, btree (id, client_ts)
    "uq_listening_events_event_client_ts" UNIQUE, btree (event_id, client_ts)
Check constraints:
    "listening_events_event_enum" CHECK (event::text = ANY (ARRAY['episode_view'::character varying, 'play_start'::character varying, 'heartbeat'::character varying, 'pause'::character varying, 'seek'::character varying, 'complete'::character varying, 'chapter_click'::character varying, 'related_exposure'::character varying, 'related_click'::character varying, 'intro_request_click'::character varying, 'outbound_click'::character varying, 'subscribe_click']::text[]))
    "listening_events_identity" CHECK (user_id IS NOT NULL OR anon_id IS NOT NULL)
    "listening_events_source_enum" CHECK (source::text = ANY (ARRAY['list'::character varying, 'share'::character varying, 'subscribe'::character varying, 'related'::character varying, 'external']::text[]))
Partitions: listening_events_2026_12 FOR VALUES FROM ('2026-12-01 00:00:00+08') TO ('2027-01-01 00:00:00+08'),
            listening_events_2027_01 FOR VALUES FROM ('2027-01-01 00:00:00+08') TO ('2027-02-01 00:00:00+08'),
            listening_events_default DEFAULT
```

Partition routing across months is also covered by
tests/test_events_api.py::test_partition_routing_across_months
(tableoid::regclass shows rows landing in listening_events_2026_12 and
listening_events_2027_01).

## How the acceptance criteria map to the evidence above

1. "同一 event_id 上报两次只入库一条（有测试）" - unique index
   uq_listening_events_event_client_ts + ON CONFLICT (event_id, client_ts)
   DO NOTHING (section 4); retries carry the same event_id with the same
   client_ts, so duplicates converge to one row; tests test_ac1_* (section 2);
   PostgreSQL 16 requires the partition key inside every unique index of a
   partitioned table, which is why the index is (event_id, client_ts) - the
   rationale and the retry semantics are documented in README.md.
2. "played_delta_sec=120 的心跳入库后为 35（有测试）" - clamp in
   app/cleansing.py applied before enqueueing; test_ac2_* asserts the stored
   rows: 120 -> 35, 20 -> 20, -5 -> 0, missing -> 0 (section 2).
3. "一批 51 条事件返回 422（有测试）" - Pydantic BatchIn max_length=50;
   test_ac3_* asserts 51 -> 422 with loc ['body','events'] and zero rows
   queued, exactly 50 accepted, empty batch -> 422 (section 2).
4. "埋点字典覆盖全部 12 种事件，每种都有字段说明与示例 JSON" -
   dictionary/PODCAST_TRACKING_DICTIONARY.md (12 rows in ticket-verbatim
   order, trigger timing, fields, parseable example JSON per event); tests
   test_dictionary_* (section 2). The full 12-row table and the example-JSON
   list are also embedded in the delivery note itself.
