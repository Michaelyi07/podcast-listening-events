# Podcast Listening Event Tracking Dictionary (S6-POD-039)

创始人播客栏目的埋点规范：12 种事件、公共字段、来源入口枚举与批量上报约束。
小程序各组件按本字典对照实现。上报接口：POST /api/mini/podcast/events，
每批最多 50 条；服务端按 event_id 去重（重试时携带同一 event_id 与同一
client_ts），丢弃 client_ts 与服务器时间相差超过 7 天的事件，
played_delta_sec 截断到 35 秒，写入按月分区的 listening_events 表。

## 事件清单（12 种，逐字对齐工单）

| event | trigger_timing | fields | example_json |
|---|---|---|---|
| episode_view | 进入单集详情页即触发（页面曝光） | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) | 见「示例 JSON」节 |
| play_start | 用户点击播放，开始播放本集 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + position_sec | 见「示例 JSON」节 |
| heartbeat | 播放中每 30 秒上报一次，携带 position_sec 与 played_delta_sec | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + position_sec, played_delta_sec | 见「示例 JSON」节 |
| pause | 用户暂停播放 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + position_sec | 见「示例 JSON」节 |
| seek | 用户拖动进度条，从 from_sec 跳到 to_sec | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + from_sec, to_sec | 见「示例 JSON」节 |
| complete | 播放进度达到单集时长的 90% 时触发一次 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + position_sec, duration_sec | 见「示例 JSON」节 |
| chapter_click | 用户在章节列表点击某一章节 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + chapter_id, position_sec | 见「示例 JSON」节 |
| related_exposure | 相关推荐卡片曝光（进入可视区域） | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + related_episode_id, slot | 见「示例 JSON」节 |
| related_click | 用户点击相关推荐中的某一单集 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + related_episode_id, slot, position_sec | 见「示例 JSON」节 |
| intro_request_click | 用户点击「申请介绍人」入口 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + slot, position_sec | 见「示例 JSON」节 |
| outbound_click | 用户点击外链（嘉宾主页等站外地址） | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + target_url, position_sec | 见「示例 JSON」节 |
| subscribe_click | 用户点击订阅节目 | 公共字段(event_id, user_id, anon_id, session_id, episode_id, client_ts, page, source) + plan, position_sec | 见「示例 JSON」节 |

## 公共字段

| field | type | 说明 | notes |
|---|---|---|---|
| event_id | string (UUID) | 客户端生成的 UUID；服务端去重键，重试时原样携带 | client generates it; the server deduplicates on it |
| user_id | string | 登录用户 ID；与 anon_id 至少提供其一 | logged-in user; mutually exclusive with anon_id is not required, but one of the two must be present |
| anon_id | string | 访客在本地随机生成的匿名 ID；不使用 openid | locally generated random ID for visitors; openid is never used |
| session_id | string (UUID) | 一次播放会话 ID，客户端生成 | playback session id |
| episode_id | string | 单集 ID | the episode the event belongs to |
| client_ts | string (ISO 8601, UTC) | 事件发生的客户端时间戳；与服务端时间相差超过 7 天的事件被丢弃 | client-side timestamp; events more than 7 days from server time are dropped |
| page | string | 触发事件的页面路径 | the page the event fired on |
| source | string enum | 来源入口：list / share / subscribe / related / external | one of list, share, subscribe, related, external |

身份规则：user_id（登录用户）或 anon_id（访客在本地随机生成）至少提供其一；
不使用 openid，请求携带 openid 会被拒绝（unknown field）。

## 事件专属字段

| field | type | 说明 | notes |
|---|---|---|---|
| position_sec | number | 播放位置（秒） | playback position in seconds |
| played_delta_sec | number | 本心跳窗口内实际播放秒数；服务端截断到 35 秒，负值与缺省按 0 入库 | seconds actually played in this heartbeat window; the server clamps it to 35, negatives and missing values are stored as 0 |
| from_sec | number | 拖动起点（秒） | seek origin in seconds |
| to_sec | number | 拖动终点（秒） | seek target in seconds |
| duration_sec | number | 单集总时长（秒） | total episode duration in seconds |
| chapter_id | string | 章节 ID | the chapter that was clicked |
| related_episode_id | string | 相关推荐指向的单集 ID | the episode shown/clicked in the related block |
| slot | string | 推荐位/入口位标识 | slot identifier of the entry point |
| target_url | string | 外链地址 | the outbound link target |
| plan | string | 订阅目标（节目/单集档位） | the subscription target |

## source 枚举

| value |
|---|
| list |
| share |
| subscribe |
| related |
| external |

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

### episode_view

```json
{
  "event": "episode_view",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0001",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "position_sec": null
}
```
### play_start

```json
{
  "event": "play_start",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0002",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "position_sec": 0
}
```
### heartbeat

```json
{
  "event": "heartbeat",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0003",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "position_sec": 120,
  "played_delta_sec": 30
}
```
### pause

```json
{
  "event": "pause",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0004",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "position_sec": 150
}
```
### seek

```json
{
  "event": "seek",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0005",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "from_sec": 60,
  "to_sec": 480
}
```
### complete

```json
{
  "event": "complete",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0006",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "position_sec": 1620,
  "duration_sec": 1800
}
```
### chapter_click

```json
{
  "event": "chapter_click",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0007",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "chapter_id": "ch-03",
  "position_sec": 300
}
```
### related_exposure

```json
{
  "event": "related_exposure",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0008",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "related_episode_id": "ep-09",
  "slot": "detail-bottom"
}
```
### related_click

```json
{
  "event": "related_click",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0009",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "related_episode_id": "ep-09",
  "slot": "detail-bottom",
  "position_sec": 210
}
```
### intro_request_click

```json
{
  "event": "intro_request_click",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0010",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "slot": "detail-side",
  "position_sec": 95
}
```
### outbound_click

```json
{
  "event": "outbound_click",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0011",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "target_url": "https://example.com/guest",
  "position_sec": 260
}
```
### subscribe_click

```json
{
  "event": "subscribe_click",
  "event_id": "0d0f4b1e-6a1c-4b7e-9f3a-2f5f8f7f0012",
  "user_id": null,
  "anon_id": "anon-7f3c9a2b-locally-generated",
  "session_id": "8b1d0c2e-3f4a-4b5c-8d6e-7f8a9b0c1d2e",
  "episode_id": "ep-012",
  "client_ts": "2026-12-08T10:00:00Z",
  "page": "pages/episode/detail",
  "source": "list",
  "plan": "show-free",
  "position_sec": 30
}
```
