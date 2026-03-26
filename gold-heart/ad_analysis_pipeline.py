#!/usr/bin/env python3
"""
ad_analysis_pipeline.py — 投放数据入库后自动分析

触发方式：
  python3 ad_analysis_pipeline.py --competitor polybuzz

分析内容：
  1. 投放基础分析（媒体/地区/素材/趋势）
  2. 配合 App 流量信息分析投放效果
  3. Web 流量趋势（从库里取）
  4. AI 推测增长策略 + 用户画像
  5. 结果写入 inbox.json（站内信）+ 历史存档

历史存档：
  resources/ad_analysis/<competitor>/<YYYY-MM>.json
"""

import argparse, json, os, sys, time
from datetime import datetime, timezone
from collections import defaultdict

AG_DIR         = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/'
TRAFFIC_DIR    = '/Users/cuishijie/delete/golden-heart/app_traffic/'
MARKET_PATH    = '/Users/cuishijie/.openclaw/workspace/diting/resources/market/market_trend.json'
INBOX_PATH     = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
AD_HISTORY_DIR = '/Users/cuishijie/.openclaw/workspace/diting/resources/ad_analysis/'
OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')
AI_MODEL       = 'google/gemini-2.0-flash-001'

COMP_ICONS = {
    'polybuzz': '🟣', 'emochi': '🩷', 'joyland': '🟢', 'talkie': '🟠',
    'crushon': '🔴', 'spicychat': '🌶️', 'privee': '🔵', 'seaart': '🎨',
    'characterai': '⚡', 'rolechar': '🎭',
}


# ── LLM ──────────────────────────────────────────────────────────────────────
def call_llm(prompt: str, max_tokens: int = 1000) -> str:
    import urllib.request
    payload = json.dumps({
        'model': AI_MODEL, 'max_tokens': max_tokens,
        'messages': [{'role': 'user', 'content': prompt}]
    }).encode()
    req = urllib.request.Request(
        'https://openrouter.ai/api/v1/chat/completions', data=payload,
        headers={'Content-Type': 'application/json',
                 'Authorization': f'Bearer {OPENROUTER_KEY}',
                 'HTTP-Referer': 'https://diting.local', 'X-Title': 'Diting'},
        method='POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())['choices'][0]['message']['content'].strip()
    except Exception as e:
        return f'[AI 调用失败: {e}]'


# ── 数据加载 ──────────────────────────────────────────────────────────────────
def load_ag(competitor: str) -> dict:
    path = os.path.join(AG_DIR, f'{competitor}_overview.json')
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)

def load_traffic(competitor: str) -> dict:
    path = os.path.join(TRAFFIC_DIR, f'{competitor}_traffic.json')
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)

def load_market() -> dict:
    try:
        with open(MARKET_PATH) as f:
            return json.load(f)
    except:
        return {}

def load_ad_history(competitor: str) -> list[dict]:
    hist_dir = os.path.join(AD_HISTORY_DIR, competitor)
    if not os.path.exists(hist_dir):
        return []
    records = []
    for fname in sorted(os.listdir(hist_dir)):
        if fname.endswith('.json'):
            try:
                with open(os.path.join(hist_dir, fname)) as f:
                    records.append(json.load(f))
            except: pass
    return records

def save_ad_history(competitor: str, record: dict):
    month = datetime.now().strftime('%Y-%m')
    hist_dir = os.path.join(AD_HISTORY_DIR, competitor)
    os.makedirs(hist_dir, exist_ok=True)
    path = os.path.join(hist_dir, f'{month}.json')
    with open(path, 'w') as f:
        json.dump(record, f, ensure_ascii=False, indent=2)
    print(f'[ad_analysis] 历史存档: {path}')

def push_inbox(subject: str, body: str, preview: str = ''):
    msgs = []
    if os.path.exists(INBOX_PATH):
        try:
            with open(INBOX_PATH) as f:
                msgs = json.load(f)
        except: pass
    new_id = max((m.get('id', 0) for m in msgs), default=0) + 1
    msgs.insert(0, {
        'id': new_id,
        'subject': subject,
        'preview': preview or body[:80].replace('\n', ' '),
        'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'unread': True,
        'body': body,
    })
    tmp = INBOX_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(msgs, f, ensure_ascii=False, indent=2)
    os.replace(tmp, INBOX_PATH)
    print(f'[inbox] 写入: {subject}')


# ── 分析主流程 ────────────────────────────────────────────────────────────────
SKIP_COMPETITORS = {'emochi'}

def run_ad_analysis(competitor: str):
    if competitor in SKIP_COMPETITORS:
        print(f'[ad_analysis] 跳过自有产品: {competitor}')
        return
    print(f'\n[ad_analysis] 开始: {competitor}')

    ag   = load_ag(competitor)
    traf = load_traffic(competitor)
    market = load_market()
    history = load_ad_history(competitor)

    if not ag:
        print(f'[ad_analysis] 无投放数据: {competitor}，跳过')
        return

    ov = ag.get('overview', {})

    # ── 1. 投放基础数据整理 ───────────────────────────────────────────
    media_list = ag.get('media_breakdown', [])[:6]
    region_list = ag.get('region_breakdown', [])[:6]
    creative_types = ag.get('creative_ratio') or ag.get('creative_types') or []

    top_media_str = ', '.join(f"{m.get('media','')}({m.get('share',0):.1f}%)" for m in media_list)
    top_region_str = ', '.join(f"{r.get('region','')}" for r in region_list)
    creative_str = ', '.join(
        (f"{c.get('ratio','')}({c.get('share',0):.1f}%)" if isinstance(c, dict) else str(c))
        for c in creative_types[:4]
    )

    # ── 2. App 流量数据 ───────────────────────────────────────────────
    gp = traf.get('google_play', {})
    ios = traf.get('app_store', {})
    st_android = (traf.get('sensor_tower') or {}).get('android', {})
    st_ios = (traf.get('sensor_tower') or {}).get('ios', {})

    gp_installs = gp.get('installs', '未知')
    gp_rating = gp.get('rating', '—')
    ios_rating = ios.get('rating', '—')
    ios_rating_count = ios.get('rating_count', 0)
    ios_rating_fmt = f"{ios_rating:.1f}分 ({ios_rating_count:,}评)" if isinstance(ios_rating, float) else '—'

    st_dl_android = st_android.get('total_downloads_alltime', '未知')
    st_dl_ios = st_ios.get('total_downloads_alltime', '未知')
    st_rev_android = st_android.get('total_revenue_alltime', '未知')
    content_rating = ios.get('content_rating', '—')

    # ── 3. Web 流量趋势（从 market 库取） ────────────────────────────
    domain_map = {
        'polybuzz': 'polybuzz.ai', 'emochi': 'emochi.com', 'joyland': 'joyland.ai',
        'talkie': 'talkie-ai.com', 'crushon': 'crushon.ai', 'characterai': 'character.ai',
    }
    comp_domain = domain_map.get(competitor, competitor + '.ai')
    web_trend_data = {}
    for rec in market.get('records', []):
        if rec.get('domain', '').replace('www.', '') == comp_domain:
            web_trend_data = rec
            break

    web_clicks = web_trend_data.get('clicks', 0)
    web_change = web_trend_data.get('change', None)
    web_str = f"Web 搜索点击 {web_clicks:,} | 环比 {web_change:+.1f}%" if web_clicks and web_change is not None else "无 Web 流量数据"

    # ── 4. 历史对比 ───────────────────────────────────────────────────
    prev = history[-1] if history else {}
    prev_total = prev.get('total_ads', 0)
    curr_total = ov.get('total_ads', 0)
    ads_growth = f"+{curr_total - prev_total:,}" if prev_total else '首次记录'

    # ── 5. AI 分析 ────────────────────────────────────────────────────
    prompt = f"""你是 AI 角色扮演产品 emochi 的竞品分析师，正在分析竞品 {competitor} 的最新投放和流量数据。

## 投放数据（AppGrowing，{ag.get('period','全部')}）
- 累计广告数: {curr_total:,}（较上期 {ads_growth}）
- 近7天广告: {ov.get('last_7d_ads',0):,}（趋势 {ov.get('last_7d_ads_pct',0):+.1f}%）
- 主要媒体: {top_media_str}
- 主要市场: {top_region_str}
- 素材格式: {creative_str}
- 覆盖地区: {ov.get('regions_count',0)} 个

## App 流量数据
- Google Play 安装: {gp_installs} | 评分: {gp_rating}
- App Store 评分: {ios_rating_fmt} | 内容分级: {content_rating}
- Sensor Tower 历史下载（Android）: {st_dl_android}
- Sensor Tower 历史下载（iOS）: {st_dl_ios}
- Sensor Tower 历史收入（Android）: {st_rev_android}

## Web 搜索流量
{web_str}

---
请用中文输出以下三个部分（每部分4-6句，有洞察，不要废话）：

### 📊 投放效果分析
（投放规模、媒体组合是否高效、近期趋势是加速还是减速、和 App 下载量的关联）

### 👤 竞品用户画像补充
（基于内容分级、主要市场、媒体渠道推断：核心用户的年龄/性别/地域/设备偏好、消费能力）

### 🚀 增长策略推测
（从投放规模、媒体选择、地区分布推断竞品当前的增长重点，以及对 emochi 的启示）"""

    ai_result = call_llm(prompt, max_tokens=1000)

    # ── 6. 历史存档 ───────────────────────────────────────────────────
    record = {
        'competitor': competitor,
        'month': datetime.now().strftime('%Y-%m'),
        'fetched_at': ag.get('fetchedAt', ''),
        'analyzed_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'total_ads': curr_total,
        'last_7d_ads': ov.get('last_7d_ads', 0),
        'last_7d_trend': ov.get('last_7d_ads_pct', 0),
        'regions_count': ov.get('regions_count', 0),
        'top_media': [m.get('media') for m in media_list[:3]],
        'top_regions': [r.get('region') for r in region_list[:3]],
        'gp_installs': gp_installs,
        'ios_rating': ios_rating,
        'ai_analysis': ai_result,
    }
    save_ad_history(competitor, record)

    # ── 7. 组装站内信 HTML ────────────────────────────────────────────
    icon = COMP_ICONS.get(competitor, '📊')
    trend_color = '#00d4aa' if ov.get('last_7d_ads_pct', 0) >= 0 else '#ff6b6b'
    trend_str = f"{ov.get('last_7d_ads_pct',0):+.1f}%"

    media_bars = ''.join(
        f'''<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
            <div style="width:70px;text-align:right;font-size:11px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{m.get("media","")}</div>
            <div style="flex:1;background:#1e2235;border-radius:3px;height:10px;overflow:hidden;">
                <div style="width:{m.get("share",0)}%;height:100%;background:linear-gradient(90deg,#7673ff,#ff6b9d);border-radius:3px;"></div>
            </div>
            <div style="width:40px;font-size:11px;color:#8b8e9f;">{m.get("share",0):.1f}%</div>
        </div>'''
        for m in media_list
    )

    region_pills = ''.join(
        f'<span style="background:rgba(255,255,255,0.06);border-radius:6px;padding:3px 8px;font-size:11px;color:#ccc;margin:2px;">{r.get("region","")}</span>'
        for r in region_list
    )

    hist_html = ''
    if len(history) >= 2:
        hist_html = '<div style="background:rgba(255,255,255,0.03);border-radius:10px;padding:12px;margin-bottom:14px;">'
        hist_html += '<div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">📈 历史对比</div>'
        hist_html += '<div style="display:flex;gap:16px;flex-wrap:wrap;">'
        for h in history[-3:]:
            hist_html += f'''<div style="text-align:center;">
                <div style="font-size:16px;font-weight:700;color:#7673ff;">{h.get("total_ads",0):,}</div>
                <div style="font-size:10px;color:#555;">{h.get("month","")}</div>
            </div>'''
        hist_html += '</div></div>'

    ai_html = ai_result.replace('\n### ', '<h4 style="color:#e0e0e0;margin:16px 0 6px;">').replace('### ', '<h4 style="color:#e0e0e0;margin:16px 0 6px;">').replace('\n', '<br>')

    body = f'''<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">

<!-- 数字卡片 -->
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px;">
  <div style="background:rgba(118,115,255,0.1);border:1px solid rgba(118,115,255,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#7673ff;">{curr_total:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">累计广告</div>
  </div>
  <div style="background:rgba(0,212,170,0.08);border:1px solid rgba(0,212,170,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:{trend_color};">{trend_str}</div>
    <div style="font-size:10px;color:#8b8e9f;">近7天趋势</div>
  </div>
  <div style="background:rgba(255,159,67,0.08);border:1px solid rgba(255,159,67,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#ff9f43;">{ov.get("regions_count",0)}</div>
    <div style="font-size:10px;color:#8b8e9f;">投放地区</div>
  </div>
  <div style="background:rgba(255,107,157,0.08);border:1px solid rgba(255,107,157,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#ff6b9d;">{gp_installs}</div>
    <div style="font-size:10px;color:#8b8e9f;">GP 安装量</div>
  </div>
</div>

<!-- App 信息 -->
<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:14px;margin-bottom:14px;display:flex;gap:20px;flex-wrap:wrap;">
  <div><span style="font-size:11px;color:#555;">iOS评分</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{ios_rating_fmt}</div></div>
  <div><span style="font-size:11px;color:#555;">内容分级</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{content_rating}</div></div>
  <div><span style="font-size:11px;color:#555;">历史下载(Android)</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{st_dl_android}</div></div>
  <div><span style="font-size:11px;color:#555;">历史下载(iOS)</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{st_dl_ios}</div></div>
  <div><span style="font-size:11px;color:#555;">Web 搜索</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{web_clicks:,} 点击</div></div>
</div>

<!-- 媒体分布 -->
<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:14px;margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">📡 媒体分布</div>
  {media_bars}
</div>

<!-- 主要地区 -->
<div style="margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">🌍 主要投放市场</div>
  <div style="display:flex;flex-wrap:wrap;">{region_pills}</div>
</div>

{hist_html}

<!-- AI 分析 -->
<div style="background:rgba(255,255,255,0.02);border-radius:12px;padding:16px;">
  {ai_html}
</div>

</div>'''

    subject = f'📡 {ag.get("app_name", competitor)} · 投放情报分析 {datetime.now().strftime("%Y-%m")}'
    preview = f'累计广告 {curr_total:,} | 近7天 {trend_str} | 投放 {ov.get("regions_count",0)} 个地区'
    push_inbox(subject, body, preview)
    print(f'[ad_analysis] ✅ 完成: {competitor}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--competitor', required=True)
    args = parser.parse_args()
    run_ad_analysis(args.competitor)
