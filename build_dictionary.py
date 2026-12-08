# -*- coding: utf-8 -*-
"""Render the Markdown tracking dictionary from app/dictionary.py (single
source of truth). Rebuild only; verification reads the shipped files."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.dictionary import (COMMON_FIELDS, DICTIONARY_HEADER, EVENT_SPECIFIC_FIELDS,
                            EVENTS, SOURCE_ENUM, example_json)

ROOT = Path(__file__).resolve().parent
TICKET = "S6-POD-039"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |",
           "|" + "|".join(["---"] * len(header)) + "|"]
    for r in rows:
        cells = [str(c).replace("|", "\\|") for c in r]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


def main() -> None:
    spec = {f[0]: f for f in EVENT_SPECIFIC_FIELDS}

    event_rows = []
    examples_md = []
    for idx, (code, trig_zh, _trig_en, specific, over) in enumerate(EVENTS, start=1):
        field_names = [f[0] for f in COMMON_FIELDS] + list(specific)
        event_rows.append((code, trig_zh,
                           "公共字段(" + ", ".join(f[0] for f in COMMON_FIELDS) + ")"
                           + (" + " + ", ".join(specific) if specific else ""),
                           "见「示例 JSON」节"))
        payload = example_json(code, over, seq=idx)
        examples_md.append(f"### {code}\n\n```json\n"
                           + json.dumps(payload, ensure_ascii=False, indent=2)
                           + "\n```")

    common_rows = [(n, t, zh, en) for n, t, zh, en in COMMON_FIELDS]
    spec_rows = [(n, t, zh, en) for n, t, zh, en in EVENT_SPECIFIC_FIELDS]

    text = f"""# Podcast Listening Event Tracking Dictionary ({TICKET})

创始人播客栏目的埋点规范：12 种事件、公共字段、来源入口枚举与批量上报约束。
小程序各组件按本字典对照实现。上报接口：POST /api/mini/podcast/events，
每批最多 50 条；服务端按 event_id 去重（重试时携带同一 event_id 与同一
client_ts），丢弃 client_ts 与服务器时间相差超过 7 天的事件，
played_delta_sec 截断到 35 秒，写入按月分区的 listening_events 表。

## 事件清单（12 种，逐字对齐工单）

{md_table(DICTIONARY_HEADER, event_rows)}

## 公共字段

{md_table(["field", "type", "说明", "notes"], common_rows)}

身份规则：user_id（登录用户）或 anon_id（访客在本地随机生成）至少提供其一；
不使用 openid，请求携带 openid 会被拒绝（unknown field）。

## 事件专属字段

{md_table(["field", "type", "说明", "notes"], spec_rows)}

## source 枚举

{md_table(["value"], [(s,) for s in SOURCE_ENUM])}

## 上报约束

| 约束 | 行为 |
|---|---|
| 每批最多 50 条 | 51 条及以上返回 422，不入队 |
| 去重 | 同一 event_id 上报两次只入库一条（ON CONFLICT DO NOTHING） |
| 时间偏移 | client_ts 与服务器时间相差超过 7 天的事件被丢弃 |
| played_delta_sec | 截断到 35 秒；负值与缺省按 0 入库 |
| 写入 | 异步队列，接口只入队即返回；队列满返回 503 |
| 性能 | 接口 P95 小于 100ms |

## 示例 JSON（每种事件一条完整可解析载荷）

访客身份示例（anon_id 本地随机生成，无 user_id）：

{chr(10).join(examples_md)}
"""
    out = ROOT / "dictionary" / "PODCAST_TRACKING_DICTIONARY.md"
    out.write_text(text, encoding="utf-8")
    print(f"built dictionary: {len(EVENTS)} events")


if __name__ == "__main__":
    main()
