#!/usr/bin/env python3
"""
traffic_analysis_pipeline.py — 流量数据入库后自动分析

触发方式：
  python3 traffic_analysis_pipeline.py --competitor polybuzz
  python3 traffic_analysis_pipeline.py --all   # 全竞品对比分析

分析内容：
  1. 流量基础变化（Web搜索点击/份额/环比）
  2. 流量 × 投放ROI 推测（流量变化 vs 广告投放量）
  3. 流量 × Bot 入库节奏（内容扩张 vs 流量增长）
  4. 关键词搜索竞争态势（SW关键词排名/份额）
  5. 竞品间流量份额消长（谁在涨谁在跌）
  6. App 流量数据补充（GP评分/评分人数）
  7. AI 综合分析 + emochi 策略建议
  → 写入 inbox.json + 历史存档
"""

import argparse, json, os, time
from datetime import datetime
from collections import Counter

SW_KW_PATH     = '/Users/cuishijie/.openclaw/workspace/diting/resources/similarweb/keyword_ai_roleplay_top100.json'
MARKET_PATH    = '/Users/cuishijie/.openclaw/workspace/diting/resources/market/market_trend.json'
DB_PATH        = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
AG_DIR         = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/'
TRAFFIC_DIR    = '/Users/cuishijie/delete/golden-heart/app_traffic/'
INBOX_PATH     = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
TRAF_HIST_DIR  = '/Users/cuishijie/.openclaw/workspace/diting/resources/traffic_analysis/'
OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')
AI_MODEL       = 'google/gemini-2.0-flash-001'

DOMAIN_MAP = {
    'polybuzz':    'polybuzz.ai',
    'emochi':      'emochi.com',
    'joyland':     'joyland.ai',
    'talkie':      'talkie-ai.com',
    'crushon':     'crushon.ai',
    'characterai': 'character.ai',
    'spicychat':   'spicychat.ai',
    'privee':      'priveeai.com',
    'seaart':      'seaart.ai',
    'rolechar':    'rolechar.com',
}
COMP_ICONS = {
    'polybuzz':'🟣','emochi':'🩷','joyland':'🟢','talkie':'🟠',
    'crushon':'🔴','spicychat':'🌶️','characterai':'⚡','seaart':'🎨',
}


def call_llm(prompt, max_tokens=1000):
    import urllib.request
    payload = json.dumps({'model': AI_MODEL, 'max_tokens': max_tokens,
                          'messages': [{'role':'user','content':prompt}]}).encode()
    req = urllib.request.Request('https://openrouter.ai/api/v1/chat/completions',
        data=payload, headers={'Content-Type':'application/json',
        'Authorization':f'Bearer {OPENROUTER_KEY}','HTTP-Referer':'https://diting.local'}, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())['choices'][0]['message']['content'].strip()
    except Exception as e:
        return f'[AI失败: {e}]'


def load_sw_kw() -> list:
    try:
        d = json.load(open(SW_KW_PATH))
        return d.get('data', [])
    except: return []


def load_market() -> list:
    try:
        d = json.load(open(MARKET_PATH))
        return d.get('records', [])
    except: return []


def load_db_bots(competitor=None) -> list:
    try:
        bots = json.load(open(DB_PATH))
        if competitor:
            bots = [b for b in bots if b.get('competitor') == competitor]
        return bots
    except: return []


def load_ag(competitor) -> dict:
    path = AG_DIR + f'{competitor}_overview.json'
    try: return json.load(open(path))
    except: return {}


def load_app_traffic(competitor) -> dict:
    path = TRAFFIC_DIR + f'{competitor}_traffic.json'
    try: return json.load(open(path))
    except: return {}


def push_inbox(subject, body, preview=''):
    msgs = []
    if os.path.exists(INBOX_PATH):
        try: msgs = json.load(open(INBOX_PATH))
        except: pass
    new_id = max((m.get('id',0) for m in msgs), default=0) + 1
    msgs.insert(0, {'id': new_id, 'subject': subject,
                    'preview': preview or body[:80].replace('\n',' '),
                    'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'unread': True, 'body': body})
    tmp = INBOX_PATH + '.tmp'
    open(tmp,'w').write(json.dumps(msgs, ensure_ascii=False, indent=2))
    os.replace(tmp, INBOX_PATH)
    print(f'[inbox] 写入: {subject}')


def save_history(competitor, record):
    month = datetime.now().strftime('%Y-%m')
    d = os.path.join(TRAF_HIST_DIR, competitor)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f'{month}.json')
    open(path,'w').write(json.dumps(record, ensure_ascii=False, indent=2))
    print(f'[traffic_analysis] 历史存档: {path}')


def parse_num(v):
    if not v: return 0
    s = str(v).lower().replace(',','').replace(' cks','').strip()
    try:
        if s.endswith('%'): return float(s[:-1])
        if s.endswith('m'): return float(s[:-1]) * 1e6
        if s.endswith('k'): return float(s[:-1]) * 1e3
        return float(s)
    except: return 0


SKIP_COMPETITORS = {'emochi'}

def run_analysis(competitor: str):
    if competitor in SKIP_COMPETITORS:
        print(f'[pipeline] 跳过自有产品: {competitor}')
        return
    print(f'\n[traffic_analysis] 开始: {competitor}')
    start = time.time()

    domain = DOMAIN_MAP.get(competitor, competitor + '.ai')
    sw_kw  = load_sw_kw()
    market = load_market()
    bots   = load_db_bots(competitor)
    ag     = load_ag(competitor)
    app_t  = load_app_traffic(competitor)
    all_bots = load_db_bots()

    # ── 1. 关键词搜索数据 (SW) ────────────────────────────────────────
    kw_item = next((x for x in sw_kw if x.get('domain','').replace('www.','') == domain), None)
    kw_rank = kw_item.get('rank', '—') if kw_item else '未上榜'
    kw_clicks = kw_item.get('clicks', 0) if kw_item else 0
    kw_share = kw_item.get('share', 0) if kw_item else 0
    kw_change = kw_item.get('change', 0) if kw_item else 0
    kw_serp = kw_item.get('serpFeatures', []) if kw_item else []

    # ── 2. 市场流量份额 (market_trend) ───────────────────────────────
    market_item = next((r for r in market if domain.replace('www.','') in r.get('domain','').replace('www.','')), None)
    mkt_share = market_item.get('share','—') if market_item else '—'
    mkt_change_raw = market_item.get('change','0%') if market_item else '0%'
    mkt_change = parse_num(mkt_change_raw)

    # ── 3. 流量 × 投放ROI ────────────────────────────────────────────
    ov = ag.get('overview', {})
    ad_total = ov.get('total_ads', 0) or 0
    ad_7d    = ov.get('last_7d_ads', 0) or 0
    ad_trend = ov.get('last_7d_ads_pct', 0) or 0

    # 简单ROI指标：流量变化 / 广告投放变化
    roi_signal = ''
    if kw_change and ad_trend:
        if kw_change > 0 and ad_trend > 0:
            roi_signal = f'流量和投放同步增长（{kw_change:+.1f}% / {ad_trend:+.1f}%），投放驱动明显'
        elif kw_change > 0 and ad_trend <= 0:
            roi_signal = f'流量增长但投放减少，可能存在自然/口碑增长'
        elif kw_change <= 0 and ad_trend > 0:
            roi_signal = f'投放增加但流量未涨，投放效率存在问题'
        else:
            roi_signal = f'流量和投放双降，整体收缩'

    # ── 4. 流量 × Bot 内容节奏 ───────────────────────────────────────
    today = datetime.now().strftime('%Y-%m')
    monthly_bots = {}
    for b in bots:
        m = (b.get('indexedAt','') or '')[:7]
        if m: monthly_bots[m] = monthly_bots.get(m, 0) + 1
    recent_months = sorted(monthly_bots.keys())[-3:]
    bot_trend = ' → '.join(f'{m}({monthly_bots[m]}个)' for m in recent_months) or '无数据'

    # ── 5. 竞品间流量份额消长 ────────────────────────────────────────
    all_comp_kw = []
    for item in sw_kw:
        d = item.get('domain','').replace('www.','')
        for comp, cd in DOMAIN_MAP.items():
            if d == cd.replace('www.',''):
                all_comp_kw.append({
                    'competitor': comp,
                    'rank': item.get('rank',99),
                    'clicks': item.get('clicks',0),
                    'share': item.get('share',0),
                    'change': item.get('change',0),
                })
    all_comp_kw.sort(key=lambda x: x['rank'])

    # ── 6. App 流量 ───────────────────────────────────────────────────
    gp = app_t.get('google_play', {})
    ios = app_t.get('app_store', {})
    gp_installs = gp.get('installs', '—')
    gp_rating   = gp.get('rating', '—')
    ios_rating  = ios.get('rating')
    ios_rating_f = f'{ios_rating:.1f}' if isinstance(ios_rating, float) else '—'
    ios_count   = ios.get('rating_count', 0)
    content_rating = ios.get('content_rating','—')

    # ── 7. AI 综合分析 ────────────────────────────────────────────────
    comp_table = '\n'.join(
        f'  {c["competitor"]}: 排名#{c["rank"]} 点击{c["clicks"]:,} 份额{c["share"]}% 环比{float(c['change'] or 0):+.1f}%'
        for c in all_comp_kw
    )

    prompt = f"""你是 AI 角色扮演产品 emochi 的竞品分析师，正在分析竞品 {competitor} 的最新流量数据。

## 搜索流量（SimilarWeb "ai roleplay" 关键词）
- 排名: #{kw_rank}
- 搜索点击: {kw_clicks:,}
- 份额: {kw_share}%
- 环比变化: {kw_change:+.1f}%
- SERP 特征: {', '.join(kw_serp) if kw_serp else '无'}

## 市场份额（SimilarWeb 行业）
- 当前份额: {mkt_share}
- 环比: {mkt_change_raw}

## 流量 × 投放信号
{roi_signal or '无法判断（数据缺失）'}
- 累计广告: {ad_total:,} | 近7天: {ad_7d:,}（{ad_trend:+.1f}%）

## Bot 内容入库节奏
{bot_trend}（共 {len(bots)} 个 Bot）

## App 数据
- GP安装: {gp_installs} 评分: {gp_rating} | iOS评分: {ios_rating_f}（{ios_count:,}评）| 内容分级: {content_rating}

## 全行业关键词排名
{comp_table or '无数据'}

---
请用中文输出（每部分3-5句，洞察具体，不废话）：

### 📈 流量变化分析
（当前搜索流量的绝对量级、趋势方向、在行业里的相对位置）

### 🔗 流量-投放-内容三角分析
（这波流量变化是投放驱动、内容驱动还是自然增长？Bot 入库节奏和流量增长是否吻合？）

### ⚔️ 竞品流量格局
（在 "ai roleplay" 关键词下，谁在抢份额、谁在失守？{competitor} 的机会和威胁是什么？）

### 🚀 对 emochi 的启示
（emochi 当前排名 #{next((c['rank'] for c in all_comp_kw if c['competitor']=='emochi'), '未上榜')}，份额 {next((c['share'] for c in all_comp_kw if c['competitor']=='emochi'), 0)}%。基于竞品流量格局，emochi 应该优先做什么？）"""

    ai_result = call_llm(prompt, max_tokens=1000)

    # ── 8. 历史存档 ───────────────────────────────────────────────────
    record = {
        'competitor': competitor,
        'month': datetime.now().strftime('%Y-%m'),
        'analyzed_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'kw_rank': kw_rank,
        'kw_clicks': kw_clicks,
        'kw_share': kw_share,
        'kw_change': kw_change,
        'mkt_share': mkt_share,
        'mkt_change': mkt_change_raw,
        'ad_total': ad_total,
        'ad_trend': ad_trend,
        'gp_installs': gp_installs,
        'ios_rating': ios_rating_f,
        'bot_count': len(bots),
        'roi_signal': roi_signal,
        'ai_analysis': ai_result,
    }
    save_history(competitor, record)

    # ── 9. 组装站内信 HTML ────────────────────────────────────────────
    trend_color = '#00d4aa' if kw_change >= 0 else '#ff6b6b'
    trend_arrow = '▲' if kw_change >= 0 else '▼'

    # 竞品排名条形图
    max_clicks = max((c['clicks'] for c in all_comp_kw), default=1) or 1
    rank_rows = ''
    for c in all_comp_kw[:8]:
        is_self = c['competitor'] == competitor
        is_emochi = c['competitor'] == 'emochi'
        pct = round(c['clicks'] / max_clicks * 100)
        color = '#7673ff' if is_self else ('#ff6b9d' if is_emochi else '#444')
        chg = float(c.get('change') or 0)
        chg_color = '#00d4aa' if chg >= 0 else '#ff6b6b'
        rank_rows += f'''<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
            <div style="width:12px;font-size:10px;color:#555;text-align:right;">#{c["rank"]}</div>
            <div style="width:80px;font-size:11px;color:{"#fff" if is_self else "#ccc"};font-weight:{"700" if is_self else "400"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{c["competitor"]}</div>
            <div style="flex:1;background:#1e2235;border-radius:3px;height:10px;overflow:hidden;">
                <div style="width:{pct}%;height:100%;background:{color};border-radius:3px;opacity:{"1" if is_self or is_emochi else "0.5"};"></div>
            </div>
            <div style="width:50px;font-size:11px;color:#8b8e9f;text-align:right;">{c["clicks"]:,}</div>
            <div style="width:50px;font-size:11px;color:{chg_color};text-align:right;">{chg:+.1f}%</div>
        </div>'''

    ai_html = ai_result.replace('\n### ','<h4 style="color:#e0e0e0;margin:16px 0 6px;">').replace('### ','<h4 style="color:#e0e0e0;margin:12px 0 6px;">').replace('\n','<br>')

    body = f'''<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">

<!-- 数字卡片 -->
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px;">
  <div style="background:rgba(118,115,255,0.1);border:1px solid rgba(118,115,255,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:22px;font-weight:800;color:#7673ff;">#{kw_rank}</div>
    <div style="font-size:10px;color:#8b8e9f;">关键词排名</div>
  </div>
  <div style="background:rgba(0,212,170,0.08);border:1px solid rgba(0,212,170,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:22px;font-weight:800;color:{trend_color};">{trend_arrow}{abs(kw_change):.1f}%</div>
    <div style="font-size:10px;color:#8b8e9f;">搜索点击环比</div>
  </div>
  <div style="background:rgba(255,159,67,0.08);border:1px solid rgba(255,159,67,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:22px;font-weight:800;color:#ff9f43;">{kw_clicks:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">月搜索点击</div>
  </div>
  <div style="background:rgba(255,107,157,0.08);border:1px solid rgba(255,107,157,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:22px;font-weight:800;color:#ff6b9d;">{kw_share}%</div>
    <div style="font-size:10px;color:#8b8e9f;">关键词份额</div>
  </div>
</div>

<!-- ROI 信号 -->
{f'<div style="background:rgba(255,255,255,0.04);border-radius:10px;padding:12px;margin-bottom:14px;font-size:13px;color:#ccc;"><span style="color:#ff9f43;font-weight:600;">⚡ 流量信号：</span>{roi_signal}</div>' if roi_signal else ''}

<!-- App 数据 -->
<div style="background:rgba(255,255,255,0.03);border-radius:10px;padding:12px;margin-bottom:14px;display:flex;gap:20px;flex-wrap:wrap;">
  <div><span style="font-size:11px;color:#555;">GP安装</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{gp_installs}</div></div>
  <div><span style="font-size:11px;color:#555;">GP评分</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{gp_rating}</div></div>
  <div><span style="font-size:11px;color:#555;">iOS评分</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{ios_rating_f} ({ios_count:,}评)</div></div>
  <div><span style="font-size:11px;color:#555;">内容分级</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{content_rating}</div></div>
  <div><span style="font-size:11px;color:#555;">Bot总量</span><div style="font-size:14px;color:#e0e0e0;font-weight:600;">{len(bots):,}</div></div>
  <div><span style="font-size:11px;color:#555;">Bot近期入库</span><div style="font-size:12px;color:#8b8e9f;">{bot_trend}</div></div>
</div>

<!-- 竞品关键词排名 -->
<div style="margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">⚔️ "ai roleplay" 搜索竞争格局</div>
  {rank_rows or '<div style="color:#555;font-size:12px;">无数据</div>'}
</div>

<!-- AI 分析 -->
<div style="background:rgba(255,255,255,0.02);border-radius:12px;padding:16px;">
  {ai_html}
</div>

</div>'''

    subject = f'📊 {competitor} · 流量情报分析 {datetime.now().strftime("%Y-%m")}'
    preview = f'搜索排名#{kw_rank} 点击{kw_clicks:,} 环比{kw_change:+.1f}% | {roi_signal[:40] if roi_signal else "—"}'
    push_inbox(subject, body, preview)
    print(f'[traffic_analysis] ✅ 完成，耗时 {round(time.time()-start,1)}s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--competitor', default='')
    parser.add_argument('--all', action='store_true', help='全竞品逐一分析')
    args = parser.parse_args()

    if args.all:
        for comp in DOMAIN_MAP:
            run_analysis(comp)
            time.sleep(2)
    elif args.competitor:
        run_analysis(args.competitor)
    else:
        print('需要 --competitor <name> 或 --all')
