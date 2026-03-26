# Emochi API 参考

> API 地址：`https://emochi-backend-k8s.flowgpt.com`
> 需要 Bearer JWT Token（从已登录用户浏览器的 Network 请求中提取）

---

## 目录
1. [鉴权获取方式](#鉴权获取方式)
2. [Bot 过滤接口](#bot-过滤接口)
3. [Tag 列表获取](#tag-列表获取)
4. [已知 Token 记录](#已知-token-记录)

---

## 鉴权获取方式

1. 在 Chrome 中打开 `https://www.emochi.com`，登录账号（cuishijie@flowgpt.com）
2. 打开 DevTools → Network → 过滤 `filter`
3. 点击首页任意 Tab，找到 `/prompt/v2/filter` 请求
4. 复制 Request Headers 中的 `authorization` 字段值（`Bearer eyJ...`）
5. 同时记录 `x-flow-userid` 字段

**Token 有效期**：约 7 天（JWT payload 中有 `exp` 字段可验证）

**快速验证 Token 是否有效**：
```bash
curl -s 'https://emochi-backend-k8s.flowgpt.com/prompt/v2/filter' \
  -H "authorization: Bearer <TOKEN>" \
  -H 'content-type: application/json' \
  -H 'origin: https://emochi.com' \
  -H 'platform: web' \
  -H 'x-flow-language: en' \
  -H 'x-flow-platform-os: web' \
  -H 'x-flow-timezone-offset: -480' \
  -H 'x-flow-userid: <USER_ID>' \
  --data-raw '{"take":"1","skip":"0","tags":[["Drama"]],"nsfw":"false","rerankBy":"ctr","tagsRelation":"or","from":"explore","deviceType":"mobile"}' \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print('OK' if d.get('prompts') else 'FAIL', d.get('message',''))"
```

---

## Bot 过滤接口

**POST** `/prompt/v2/filter`

### 请求 Body

```json
{
  "take": "50",
  "skip": "0",
  "tags": [["Drama"]],
  "nsfw": "false",
  "rerankBy": "ctr",
  "tagsRelation": "or",
  "from": "explore",
  "deviceType": "mobile"
}
```

**参数说明：**

| 参数 | 说明 | 示例 |
|---|---|---|
| `take` | 每页数量（字符串） | `"50"` |
| `skip` | 跳过数量（翻页用） | `"0"`, `"50"` |
| `tags` | Tag 过滤，二维数组（外层 OR，内层 AND） | `[["Drama"]]` / `[["Drama","Romance"]]` |
| `nsfw` | 是否包含 NSFW 内容 | `"false"` / `"true"` |
| `rerankBy` | 排序方式 | `"ctr"`（点击率）/ `"hot"` |
| `tagsRelation` | 多 tag 关系 | `"or"` / `"and"` |
| `from` | 来源页面 | `"explore"` |
| `deviceType` | 设备类型 | `"mobile"` / `"desktop"` |

### 返回结构

```json
{
  "prompts": [
    {
      "id": "xxx",
      "title": "Bot Name",
      "uri": "bot-name-abc123",
      "description": "描述",
      "coverURL": "https://...",
      "thumbnailURL": "https://...",
      "uses": 12345678,
      "conversationCount": 12345678,
      "saves": 9876,
      "displayFollowers": 9876,
      "nsfw": false,
      "Tag": [
        {"id": "uuid", "name": "Drama"},
        {"id": "uuid", "name": "Romance"}
      ],
      "User": {
        "id": "xxx",
        "name": "Creator Name",
        "uri": "creator-uri"
      },
      "createdAt": "2025-01-01T00:00:00.000Z"
    }
  ]
}
```

**写入主数据库的字段映射：**

| API 字段 | 数据库字段 | 备注 |
|---|---|---|
| `id` | `id` | - |
| `title` | `name` | - |
| `conversationCount` / `uses` | `chatCount` | 两者通常相同 |
| `thumbnailURL` | `avatar` | - |
| `description` | `subtitle` | - |
| `/character/<uri>/chat` | `url` | 拼接 |
| `Tag[].name` | `tags` | 取 name 数组 |
| 固定值 `"emochi"` | `competitor` | - |

---

## Tag 列表获取

Tag 列表从 emochi 首页 HTML 解析，无需 API 鉴权：

```python
import urllib.request, re

req = urllib.request.Request('https://www.emochi.com', headers={'User-Agent': 'Mozilla/5.0'})
with urllib.request.urlopen(req) as resp:
    raw = resp.read().decode('utf-8', errors='ignore')

tags_raw = re.findall(r'aria-controls="panel-([0-9a-f-]+)"[^>]*>([^<]+)</button>', raw)
tags = [{"id": uid, "name": name} for uid, name in tags_raw]
# 结果：72 个 tag
```

**已知 72 个 Tag（按首页顺序）：**
Today, Drama, Loyal, Fictional, Student, Novel, Playful, Slice of life, Possessive, Romance, Protective, Love interest, Friend, Stranger, Supernatural, Potential love, Psychological, Comedy, Kind, School, Coming of Age, Secretive, Intelligent, Arrogant, RPG, Gentle, Mature, Family, Affectionate, Manipulative, Adventure, Violent, Emotional, Strong-willed, Dominant, Shy, Mafia, Classmate, Introverted, Spouse, Friendship, Protector, Enemy, Fantasy, Jealous, Boyfriend, BL, Obsessive lover, Romantic partner, Leader, Demi-human, Aristocrat, Husband, Adventurer, Wealthy, Hostile, Captor, Sarcastic, Conflict, Forbidden love, Strict, Rival, Mystery, Horror, CEO, Hero, Sibling, Parent, Idol, Bully, Athlete, Lover

**已知空 Tag（API 返回 0 结果）：**
Novel, Potential love, Coming of Age, RPG, BL, Forbidden love, CEO

---

## 已知 Token 记录

| 日期 | 账号 | User ID | 备注 |
|---|---|---|---|
| 2026-03-18 | cuishijie@flowgpt.com | 3tcL4KaF2af92bcqjqljD | 已验证可用，约 7 天后过期 |

> Token 本身较长（约 500 字符），需要时从 `memory/2026-03-18.md` 或实时从浏览器重新获取。
