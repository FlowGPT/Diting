---
name: diting
description: 谛听（Diting）是针对 AI Character 赛道的自动化竞品情报系统——通过持续集成竞品 AI Character 推荐数据、流量数据、投放数据，交叉分析识别爆款 AI Character 特征、定位内容垂类空白、分析竞品增长策略。支持以下操作：(1) 从 Polybuzz/Joyland/Emochi/Talkie 等平台批量同步 Bot 数据；(2) 通过 Similarweb PRO（sim.3ue.co）抓取关键词流量排行与竞品站点监控；(3) 通过 AppGrowing Global 抓取竞品广告投放概览并生成策略推论；(4) 通过 PiPiAds 获取竞品 TikTok 广告素材与 Hook 文案；(5) 更新谛听看板（http://localhost:5142）并验证数据正确；(6) 数据版本存档与多快照对比分析；(7) Bot 垂类向量相似度分析，爬虫完成后自动推送站内信报告。触发关键词："谛听"、"看板"、"竞品情报"、"Polybuzz"、"Emochi"、"Talkie"、"Similarweb"、"AppGrowing"、"关键词排行"、"每日更新"、"爆款Bot"、"增长分析"、"投放数据"、"向量库"、"垂类分析"、"站内信"。
---

# 谛听 Diting — 竞品情报技能（v10.0）

## 项目定位

通过持续集成竞品 AI Character 推荐数据、流量数据、投放数据，交叉分析识别爆款 AI Character 特征、定位内容垂类空白、分析竞品增长策略。

### 内容垂类补全建议
每天定时抓取各平台推荐 Bot，长期维护一个向量库，对 AI Character 的名称、描述、标签做聚类分析，可以画出竞品的内容画像分布图——哪些垂类是对手的重兵区（如 Yandere、BL），哪些是空白地带。与自身产品对比后，直接给出补全建议。

### 老牌竞品增长归因
长期积累后，将某个竞品的月度流量变化、推荐 AI Character 画像结构演化、高频投放素材风格变化对齐时间轴，可以还原出它的增长路径——是靠内容迭代、买量、还是某类爆款角色带动的自然增长。

### 新入场竞品快速画像
一个新网站出现在 AI Character 关键词排名里，持续集成它的流量来源、推荐 AI Character 画像、投放数据，三个维度短期内就能合成出：它的核心用户是谁、内容差异化在哪、用什么渠道在拉量。

看板地址：`http://localhost:5142`
看板服务进程：`node ~/.openclaw/workspace/diting/scripts/diting_server.js`

---

## 一、Bot 数据库更新（爬虫服务 5200）

### 爬虫服务
- **地址**：`http://localhost:5200`
- **启动方式**：由用户手动启动，需确认服务在线
- 爬取完成后**自动推送至谛听主数据库**，新 bot 自动写入精确 `indexedAt` 时间（Asia/Shanghai）

### 通用进度查询

```bash
# 轮询进度
curl http://localhost:5200/jobs/<job_id>

# 查看所有任务
curl http://localhost:5200/jobs

# 取消任务
curl -X POST http://localhost:5200/jobs/<job_id>/cancel
```

### 进度字段说明

| 字段 | Polybuzz | Talkie |
|---|---|---|
| 当前进度单元 | `current_tag` | `current_phase` |
| 已完成数 | `tags_done` | `phases_done` |
| 总数 | `tags_total` | `phases_total` |
| 新增入库 | `push_added` | `push_added` |
| 更新已有 | `push_updated` | `push_updated` |

### 更新后验证
1. 确认 `status: completed`，`errors` 为空
2. 访问 `http://localhost:5142/?comp=polybuzz` 确认资源展示数量有增长
3. 新入库 bot 会自动排在列表最前面（按 `indexedAt` 倒序）

### 看板实时进度条幅
`/dashboard` 页面每 3 秒轮询 `/api/jobs-proxy` 代理接口，有任务运行时自动显示入库进度条幅（含竞品名、当前 tag/phase、进度百分比、新增/更新数），完成后自动消失。

---

## 二、AppGrowing Global 投放数据同步

### 用途
抓取竞品在 AppGrowing Global 的广告投放概览，入库后自动展示在 `/adboard` 投放看板，并生成策略推论。

### 操作流程
1. 用已登录的 Chrome 打开目标竞品的 AppGrowing 概览页
2. 让 Agent 通过浏览器插件读取页面文本（`document.body.innerText`）
3. Agent 解析并写入 `resources/appgrowing/<competitor>_overview.json`
4. 同时在 `resources/appgrowing/snapshots/` 保存快照副本

### 数据结构

```json
{
  "competitor": "polybuzz",
  "app_name": "PolyBuzz: Chat with Characters",
  "source": "AppGrowing Global",
  "fetchedAt": "2026-03-18",
  "snapshotId": "2026-03-18T21:10",
  "snapshotAt": "2026-03-18 21:10",
  "snapshotNote": "首次同步",
  "period": "全部",
  "overview": {
    "total_ads": 113657,
    "last_7d_ads": 5523,
    "last_7d_ads_pct": 38.87,
    "last_7d_creatives": 2219,
    "first_seen": "2023-06-18",
    "last_seen": "2026-03-18",
    "regions_count": 88,
    "media_count": 19
  },
  "chart_period_ads": 29136,
  "media_breakdown": [...],
  "region_breakdown": [...],
  "creative_ratio": [...],
  "influencer_breakdown": [...],
  "influencer_total": 41,
  "ad_format_count": 13
}
```

### 快照对比
每次同步时保留历史快照（`snapshots/` 目录），后续可对比：
- 广告总数增减
- 媒体/地区份额变化
- 合作达人变动

### 浏览器操作细节（实战经验）

- profile 用 `my-chrome`（extension 驱动，port 18792），不用 `user` 或 `chrome-relay`
- 用 `browser(action=tabs)` 找到目标 tab 的 `targetId`，后续所有操作带上此 id
- 页面滚动容器是 `.ago-scroll-content`，用 JS 控制：
  ```js
  document.querySelector('.ago-scroll-content').scrollTop = <值>
  ```
- 分段截图抓数据：0 → 800 → 1500 → 2275（满），每段截一张
- 「合作达人」如果显示「暂无数据」，`influencer_total` 填 0，`influencer_breakdown` 填 `[]`，不是漏爬
- `evaluate` 里不能用 `const`/`let`/`;` 分隔多句，只能单表达式或用 `,` 连接

### 已同步竞品

| 竞品 | 文件 | 同步时间 | 统计周期 |
|---|---|---|---|
| Polybuzz | `polybuzz_overview.json` | 2026-03-18T21:10 | 全部 |
| Talkie | `talkie_overview.json` | 2026-03-19T10:44 | 近180天 |
| Emochi | `emochi_overview.json` | 2026-03-19T10:54 | 近180天 |
| Joyland | `joyland_overview.json` | 2026-03-19T13:10 | 近90天 |

---

## 三、Similarweb PRO 数据抓取

### 平台信息
- **入口**：`https://dash.3ue.co/` → OPEN → `https://sim.3ue.co/`
- **账号**：`cuishijie` / `qazwsx1234`
- **订阅**：Similarweb PRO 全球版，有效期至 2026-07-29
- **鉴权**：Cookie（`GMITM_token` 有效期约3天）

### 关键词流量排行抓取

```bash
curl -s 'https://sim.3ue.co/widgetApi/KeywordAnalysisV2/KeywordAnalysisOrganic/Table?country=999&keys=ai+roleplay&latest=28d&sort=Share&asc=false...' \
 -H 'Cookie: <从浏览器获取的完整 cookie>'
```

详见 `references/similarweb_api.md`。

---

## 四、看板菜单说明

| 路径 | 菜单 | 功能 |
|---|---|---|
| `/dashboard` | 📊 数据看板 | 总览统计、竞品圆环图、Top Bot、入库趋势、实时动态流、入库进度条幅；右上角📬站内信入口 |
| `/` | 🤖 Bot 资源库 | Bot 列表（按入库时间倒序）、搜索（支持 name/id）、hover 展示入库时间 |
| `/tags` | 🏷️ Tag 聚合 | Tag 分布统计 |
| `/keywords` | 🔍 关键词情报 | Similarweb 关键词流量排行 |
| `/adboard` | 📡 投放看板 | AppGrowing 投放概览、策略推论、pipiads 素材分析（按竞品切换）|
| `/ads` | 📺 投放素材库 | pipiads 素材卡片列表 |

---

## 五、Bot 垂类向量分析

### 技术栈
- **向量库**：ChromaDB（持久化，`resources/vector_db/`）
- **Embedding 模型**：`paraphrase-multilingual-MiniLM-L12-v2`（本地，384维，支持中英混合）
- **Python 环境**：`diting/.venv/`（Python 3.14 venv）

### 相似度阈值（跨平台校准后）
| 阈值 | 语义 |
|---|---|
| `>0.80` | 同类（高度重合） |
| `0.65~0.80` | 同大类 |
| `<0.65` | 疑似新垂类 |
| 文本长度 < 15 | 信息不足，无法判断 |

### 脚本说明
| 脚本 | 用途 |
|---|---|
| `vec_build.py --rebuild` | 全量重建向量库（首次或强制重建） |
| `vec_build.py` | 增量补全（跳过已入库 id） |
| `vec_analyze.py --mode diff --competitor talkie --output print` | 打印分析结果 |
| `vec_analyze.py --mode diff --since 2026-03-19 --output inbox` | 分析并推站内信 |
| `vec_update.py --since 2026-03-19 --analyze` | 增量更新向量库 + 触发分析 |

### 自动触发链路
爬虫 service.py 的四个 worker（polybuzz/joyland/talkie/emochi）在 `status=completed` 后自动调用 `_post_job_hook(job)`，异步启动 `vec_update.py`，完成后报告写入 `resources/inbox.json`，看板站内信红点自动亮起。

### 站内信接口
- `GET /api/inbox` — 拉取所有消息
- `POST /api/inbox` body `{id}` — 标记已读

### 常用命令
```bash
# 激活 venv
cd ~/.openclaw/workspace/diting && source .venv/bin/activate

# 全量重建向量库
python3 scripts/vec_build.py --rebuild

# 手动触发今日分析并推站内信
python3 scripts/vec_update.py --since 2026-03-19 --analyze

# 仅分析某竞品，打印结果
python3 scripts/vec_analyze.py --mode diff --competitor talkie --output print
```

### 注意事项
- Talkie bot 大多只有名字，无 description/tag，相似度天然偏低，大量落入"信息不足"或"疑似新垂类"，属正常现象
- `vec_update.log` 在 `/tmp/vec_update.log`，可查看异步触发日志

---

## 六、看板菜单说明

```bash
# 存档命令
mkdir -p ~/.openclaw/workspace/backups/diting_v<版本>_<日期>
cp -r diting/resources backups/diting_v<版本>_<日期>/
cp -r diting/scripts backups/diting_v<版本>_<日期>/
cp diting/SKILL.md backups/diting_v<版本>_<日期>/
```