# -*- coding: utf-8 -*-
"""Single source of truth for the podcast listening-event tracking dictionary.

12 event types, verbatim from the ticket, plus the common field set and the
lost... no: the shared field definitions. build_dictionary.py renders the
Markdown dictionary from this module; tests import the data directly.
"""
from __future__ import annotations

COMMON_FIELDS = [
    ("event_id", "string (UUID)", "客户端生成的 UUID；服务端去重键，重试时原样携带",
     "client generates it; the server deduplicates on it"),
    ("user_id", "string", "登录用户 ID；与 anon_id 至少提供其一",
     "logged-in user; mutually exclusive with anon_id is not required, but one of the two must be present"),
    ("anon_id", "string", "访客在本地随机生成的匿名 ID；不使用 openid",
     "locally generated random ID for visitors; openid is never used"),
    ("session_id", "string (UUID)", "一次播放会话 ID，客户端生成", "playback session id"),
    ("episode_id", "string", "单集 ID", "the episode the event belongs to"),
    ("client_ts", "string (ISO 8601, UTC)", "事件发生的客户端时间戳；与服务端时间相差超过 7 天的事件被丢弃",
     "client-side timestamp; events more than 7 days from server time are dropped"),
    ("page", "string", "触发事件的页面路径", "the page the event fired on"),
    ("source", "string enum", "来源入口：list / share / subscribe / related / external",
     "one of list, share, subscribe, related, external"),
]

EVENT_SPECIFIC_FIELDS = [
    ("position_sec", "number", "播放位置（秒）", "playback position in seconds"),
    ("played_delta_sec", "number", "本心跳窗口内实际播放秒数；服务端截断到 35 秒，负值与缺省按 0 入库",
     "seconds actually played in this heartbeat window; the server clamps it to 35, negatives and missing values are stored as 0"),
    ("from_sec", "number", "拖动起点（秒）", "seek origin in seconds"),
    ("to_sec", "number", "拖动终点（秒）", "seek target in seconds"),
    ("duration_sec", "number", "单集总时长（秒）", "total episode duration in seconds"),
    ("chapter_id", "string", "章节 ID", "the chapter that was clicked"),
    ("related_episode_id", "string", "相关推荐指向的单集 ID", "the episode shown/clicked in the related block"),
    ("slot", "string", "推荐位/入口位标识", "slot identifier of the entry point"),
    ("target_url", "string", "外链地址", "the outbound link target"),
    ("plan", "string", "订阅目标（节目/单集档位）", "the subscription target"),
]

# (event, trigger_zh, trigger_en, specific fields used, example dict)
# The example JSON is a complete, parseable payload for the event type.
EVENTS = [
    ("episode_view",
     "进入单集详情页即触发（页面曝光）",
     "fired when the episode detail page is exposed",
     [],
     dict(page="pages/episode/detail", position_sec=None)),
    ("play_start",
     "用户点击播放，开始播放本集",
     "fired when the user starts playing the episode",
     ["position_sec"],
     dict(position_sec=0)),
    ("heartbeat",
     "播放中每 30 秒上报一次，携带 position_sec 与 played_delta_sec",
     "fired every 30 seconds during playback with position_sec and played_delta_sec",
     ["position_sec", "played_delta_sec"],
     dict(position_sec=120, played_delta_sec=30)),
    ("pause",
     "用户暂停播放",
     "fired when the user pauses playback",
     ["position_sec"],
     dict(position_sec=150)),
    ("seek",
     "用户拖动进度条，从 from_sec 跳到 to_sec",
     "fired when the user seeks from from_sec to to_sec",
     ["from_sec", "to_sec"],
     dict(from_sec=60, to_sec=480)),
    ("complete",
     "播放进度达到单集时长的 90% 时触发一次",
     "fired once when playback progress reaches 90% of the episode duration",
     ["position_sec", "duration_sec"],
     dict(position_sec=1620, duration_sec=1800)),
    ("chapter_click",
     "用户在章节列表点击某一章节",
     "fired when the user clicks a chapter in the chapter list",
     ["chapter_id", "position_sec"],
     dict(chapter_id="ch-03", position_sec=300)),
    ("related_exposure",
     "相关推荐卡片曝光（进入可视区域）",
     "fired when the related-episodes card becomes visible",
     ["related_episode_id", "slot"],
     dict(related_episode_id="ep-09", slot="detail-bottom")),
    ("related_click",
     "用户点击相关推荐中的某一单集",
     "fired when the user clicks an episode in the related block",
     ["related_episode_id", "slot", "position_sec"],
     dict(related_episode_id="ep-09", slot="detail-bottom", position_sec=210)),
    ("intro_request_click",
     "用户点击「申请介绍人」入口",
     "fired when the user taps the intro-request entry",
     ["slot", "position_sec"],
     dict(slot="detail-side", position_sec=95)),
    ("outbound_click",
     "用户点击外链（嘉宾主页等站外地址）",
     "fired when the user taps an outbound link",
     ["target_url", "position_sec"],
     dict(target_url="https://example.com/guest", position_sec=260)),
    ("subscribe_click",
     "用户点击订阅节目",
     "fired when the user taps subscribe",
     ["plan", "position_sec"],
     dict(plan="show-free", position_sec=30)),
]

SOURCE_ENUM = ("list", "share", "subscribe", "related", "external")

DICTIONARY_HEADER = ["event", "trigger_timing", "fields", "example_json"]


def example_json(event_code, overrides, seq: int = 1):
    """Build a complete parseable example payload for one event type; each
    event gets its own event_id so teams copying examples verbatim do not
    trip server-side deduplication."""
    payload = {
        "event": event_code,
        "event_id": f"0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f{seq:04d}",
        "user_id": None,
        "anon_id": "anon-7f3c9a2b-locally-generated",
        "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
        "episode_id": "ep-012",
        "client_ts": "2026-12-08T10:00:00Z",
        "page": "pages/episode/detail",
        "source": "list",
    }
    payload.update({k: v for k, v in overrides.items() if v is not None or k in ("position_sec",)})
    return payload
