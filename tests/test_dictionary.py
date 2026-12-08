# -*- coding: utf-8 -*-
"""AC4: the shipped dictionary covers all 12 event types, each with field
descriptions and parseable example JSON. Reads the shipped .md file, not the
data module, for the row-level checks (the delivery note embeds the same
content because the platform reviewer only reads the note text)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DICT_MD = ROOT / "dictionary" / "PODCAST_TRACKING_DICTIONARY.md"

TICKET_CODES = [
    "episode_view", "play_start", "heartbeat", "pause", "seek", "complete",
    "chapter_click", "related_exposure", "related_click", "intro_request_click",
    "outbound_click", "subscribe_click",
]


def parse_dictionary_rows(md: str) -> list[dict]:
    section = md.split("## 事件清单", 1)[1].split("## 公共字段", 1)[0]
    rows = []
    for m in re.finditer(r"^\| ([a-z_]+) \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$", section, re.M):
        if m.group(3).strip() == "fields":
            continue  # header row
        rows.append({"event": m.group(1), "trigger": m.group(2).strip(),
                     "fields": m.group(3).strip(), "example": m.group(4).strip()})
    return rows


def parse_examples(md: str) -> dict:
    section = md.split("## 示例 JSON", 1)[1]
    out = {}
    for m in re.finditer(r"### ([a-z_]+)\n\n```json\n(.*?)\n```", section, re.S):
        out[m.group(1)] = json.loads(m.group(2))
    return out


@pytest.mark.anyio
async def test_dictionary_covers_all_12_events():
    md = DICT_MD.read_text(encoding="utf-8")
    rows = parse_dictionary_rows(md)
    assert len(rows) == 12, f"rows={len(rows)}"
    assert [r["event"] for r in rows] == TICKET_CODES  # verbatim ticket order
    for r in rows:
        assert r["trigger"].strip(), r["event"]      # 触发时机 non-empty
        assert "公共字段" in r["fields"], r["event"]  # fields description present


@pytest.mark.anyio
async def test_dictionary_examples_parse_and_carry_required_fields():
    md = DICT_MD.read_text(encoding="utf-8")
    examples = parse_examples(md)
    assert set(examples) == set(TICKET_CODES)
    common = {"event_id", "session_id", "episode_id", "client_ts", "page",
              "source", "anon_id"}
    for code, payload in examples.items():
        assert common.issubset(payload), code
        assert payload["event"] == code
        assert "openid" not in payload, code          # never openid
        json.dumps(payload)  # serializable


@pytest.mark.anyio
async def test_dictionary_heartbeat_row_carries_position_and_delta():
    md = DICT_MD.read_text(encoding="utf-8")
    rows = {r["event"]: r for r in parse_dictionary_rows(md)}
    hb = rows["heartbeat"]
    assert "position_sec" in hb["fields"]
    assert "played_delta_sec" in hb["fields"]
    ex = parse_examples(md)["heartbeat"]
    assert "position_sec" in ex and "played_delta_sec" in ex


@pytest.mark.anyio
async def test_dictionary_no_openid_anywhere():
    md = DICT_MD.read_text(encoding="utf-8")
    # the phrase 不使用 openid / openid is never used explains the rule; the
    # prohibition text is allowed, an openid *field* in any example is not
    assert '"openid"' not in md and "openid:" not in md


@pytest.mark.anyio
async def test_dictionary_seek_and_complete_fields():
    md = DICT_MD.read_text(encoding="utf-8")
    rows = {r["event"]: r for r in parse_dictionary_rows(md)}
    assert "from_sec" in rows["seek"]["fields"]
    assert "to_sec" in rows["seek"]["fields"]
    examples = parse_examples(md)
    assert examples["seek"]["from_sec"] < examples["seek"]["to_sec"]
    assert examples["complete"]["position_sec"] >= 0.9 * examples["complete"]["duration_sec"]
