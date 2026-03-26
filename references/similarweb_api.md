# Similarweb PRO API 参考（sim.3ue.co 代理）

> 所有接口均通过 `https://sim.3ue.co` 代理访问，需附带有效 Cookie（见 SKILL.md 鉴权章节）。
> `x-sw-page` header 对应原始 Similarweb PRO 页面 URL，影响后端路由，必须正确填写。

---

## 目录

1. [通用请求头](#通用请求头)
2. [关键词分析](#关键词分析)
3. [单域名流量概览](#单域名流量概览)
4. [竞品发现](#竞品发现)
5. [流量来源分解](#流量来源分解)
6. [地区参数表](#地区参数表)

---

## 通用请求头

```bash
-H 'Referer: https://sim.3ue.co/'
-H 'x-requested-with: XMLHttpRequest'
-H 'User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36'
-H 'accept: application/json'
-H 'content-type: application/json; charset=utf-8'
-H 'Cookie: <完整 cookie>'
```

`x-sw-page` 需根据每个接口设置（见各接口说明）。

---

## 关键词分析

### 有机搜索流量竞品排行

**接口路径：** `/widgetApi/KeywordAnalysisV2/KeywordAnalysisOrganic/Table`

**对应页面：** `https://pro.similarweb.com/#/digitalsuite/acquisition/keyword/organic/search/{country}/{period}/keywordAnalysis_2?keyword={keyword}`

**参数：**

| 参数 | 类型 | 说明 | 示例 |
|---|---|---|---|
| `keys` | string | 关键词（空格用 `+` 替换） | `ai+roleplay` |
| `country` | int | 地区代码（见地区表） | `999`（全球） |
| `latest` | string | 时间窗口 | `28d` / `3m` / `6m` |
| `from` / `to` | string | 日期范围（`YYYY|MM|DD`） | `2026|02|16` |
| `webSource` | string | 设备来源 | `Total` / `Desktop` / `MobileWeb` |
| `sort` | string | 排序字段 | `Share` / `Clicks` |
| `asc` | bool | 升序 | `false` |
| `includeSubDomains` | bool | 包含子域名 | `true` |
| `sourceType` | string | 来源类型 | `all` / `organic` / `paid` |

**完整示例（ai roleplay，全球，近28天）：**
```
GET https://sim.3ue.co/widgetApi/KeywordAnalysisV2/KeywordAnalysisOrganic/Table?country=999&iso=%5Bobject+Object%5D&to=2026%7C03%7C15&from=2026%7C02%7C16&isWindow=true&isDaily=false&latest=28d&mtd=false&webSource=Total&selectedPageTab=Total&timeGranularity=Monthly&ignoreFilterConsistency=false&keys=ai+roleplay&Device=Total&includeSubDomains=true&sourceType=all&sort=Share&asc=false

x-sw-page: https://pro.similarweb.com/#/digitalsuite/acquisition/keyword/organic/search/999/28d/keywordAnalysis_2?keyword=ai%20roleplay&mtd=false&webSource=Total&selectedPageTab=Total
```

**返回关键字段：**
```json
{
  "TotalCount": 124,
  "Data": [
    {
      "Domain": "polybuzz.ai",
      "Clicks": 1710.0,
      "Share": 0.0779,
      "Change": 1.026,
      "TopUrl": "polybuzz.ai",
      "SerpFeatures": ["organic"]
    }
  ]
}
```

---

## 单域名流量概览

### 网站整体流量

**接口路径：** `/widgetApi/SiteOverviewNew/SiteOverview`

**对应页面：** `https://pro.similarweb.com/#/digitalsuite/websiteoverview/overview/country:999/{period}/{domain}`

**参数：**

| 参数 | 说明 | 示例 |
|---|---|---|
| `keys` | 域名 | `polybuzz.ai` |
| `country` | 地区 | `999` |
| `from` / `to` | 日期范围 | `2026|02|01` |
| `isWindow` | 滚动窗口 | `true` |

**示例：**
```
GET https://sim.3ue.co/widgetApi/SiteOverviewNew/SiteOverview?keys=polybuzz.ai&country=999&from=2026|01|01&to=2026|03|01&isWindow=false&latest=3m

x-sw-page: https://pro.similarweb.com/#/digitalsuite/websiteoverview/overview/country:999/3m/polybuzz.ai
```

**返回关键字段：**
```json
{
  "Visits": 5000000,
  "UniqueVisitors": 2000000,
  "PagesPerVisit": 3.5,
  "AvgVisitDuration": 180,
  "BounceRate": 0.45,
  "MobileShare": 0.72
}
```

---

## 竞品发现

### 相似与竞争网站

**接口路径：** `/widgetApi/CompetitorsNew/CompetitorsAndSimilarSites`

**对应页面：** `https://pro.similarweb.com/#/digitalsuite/competitiveanalysis/competitors/country:999/{period}/{domain}`

**示例：**
```
GET https://sim.3ue.co/widgetApi/CompetitorsNew/CompetitorsAndSimilarSites?keys=polybuzz.ai&country=999&from=2026|01|01&to=2026|03|01&isWindow=false&latest=3m&includeSubDomains=true

x-sw-page: https://pro.similarweb.com/#/digitalsuite/competitiveanalysis/competitors/country:999/3m/polybuzz.ai
```

**返回：** 相似网站列表（含相似度分、月访问量、访问时长等）

---

## 流量来源分解

### 各渠道流量占比

**接口路径：** `/widgetApi/TrafficAndEngagement/VisitsBreakdown`

**对应页面：** `https://pro.similarweb.com/#/digitalsuite/websiteoverview/traffic-sources/country:999/{period}/{domain}`

**示例：**
```
GET https://sim.3ue.co/widgetApi/TrafficAndEngagement/VisitsBreakdown?keys=polybuzz.ai&country=999&from=2026|01|01&to=2026|03|01&isWindow=false&latest=3m

x-sw-page: https://pro.similarweb.com/#/digitalsuite/websiteoverview/traffic-sources/country:999/3m/polybuzz.ai
```

**返回：** 直接访问、搜索、社交、引荐、邮件、展示广告各渠道占比

---

## 地区参数表

| country 代码 | 地区 |
|---|---|
| `999` | 全球 |
| `840` | 美国 |
| `826` | 英国 |
| `156` | 中国 |
| `392` | 日本 |
| `410` | 韩国 |
| `356` | 印度 |
| `76` | 巴西 |
| `276` | 德国 |
| `250` | 法国 |

---

## 注意事项

1. **Cookie 有效期约 3 天**，过期后接口返回 401/403，需重新从浏览器提取
2. **`x-sw-page` header 必须与接口一致**，否则代理可能路由到错误节点
3. **每日配额**：当前账号 PRO 全球版，配额使用率显示 0%（充足）
4. **`iso` 参数**：通常传 `%5Bobject+Object%5D`（即 `[object Object]`），保持原样即可
5. **时间格式**：`from`/`to` 使用 `YYYY|MM|DD`（竖线分隔），URL 编码为 `%7C`
