#!/usr/bin/env python3
"""
weekly_report_pipeline.py — 谛听周报生成

触发方式：
  python3 weekly_report_pipeline.py

生成内容：
  1. 本周数据概览（Bot库/向量库/新增竞品）
  2. 搜索流量格局（SW关键词排名变化）
  3. 投放强度 TOP 5（广告量+趋势）
  4. 内容垂类洞察（新增Bot的tag分布）
  5. 竞品热度 TOP Bot
  6. emochi 在行业中的位置
  7. AI 本周核心洞察 + 下周建议
  → 写入 inbox.json
"""

import json, os, time
from datetime import datetime, timedelta
from collections import Counter

SW_KW_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/similarweb/keyword_ai_roleplay_top100.json'
MARKET_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/market/market_trend.json'
DB_PATH      = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
AG_DIR       = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/'
VECDB_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
INBOX_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')
AI_MODEL     = 'google/gemini-2.0-flash-001'

COMP_COLORS = {
    'polybuzz':'#7673ff','emochi':'#ff6b9d','joyland':'#00d4aa','talkie':'#ff9f43',
    'crushon':'#e17055','spicychat':'#fd79a8','characterai':'#54a0ff','character_ai':'#54a0ff',
    'privee':'#a29bfe','seaart':'#ffeaa7','rolechar':'#00cec9','rolechat':'#00cec9',
    'fantasia':'#f368e0',
}
DOMAIN_MAP = {
    'polybuzz.ai':'polybuzz','emochi.com':'emochi','joyland.ai':'joyland',
    'talkie-ai.com':'talkie','crushon.ai':'crushon','character.ai':'characterai',
    'spicychat.ai':'spicychat',
}


def call_llm(prompt, max_tokens=1200):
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


def push_inbox(subject, body, preview=''):
    msgs = []
    if os.path.exists(INBOX_PATH):
        try: msgs = json.load(open(INBOX_PATH))
        except: pass
    new_id = max((m.get('id',0) for m in msgs), default=0) + 1
    msgs.insert(0, {'id':new_id,'subject':subject,
                    'preview': preview or body[:80].replace('\n',' '),
                    'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'unread':True,'body':body})
    tmp = INBOX_PATH + '.tmp'
    open(tmp,'w').write(json.dumps(msgs, ensure_ascii=False, indent=2))
    os.replace(tmp, INBOX_PATH)
    print(f'[inbox] 写入: {subject}')


def run_weekly():
    print('[weekly] 生成周报...')
    start = time.time()
    today = datetime.now()
    week_start = (today - timedelta(days=7)).strftime('%Y-%m-%d')
    week_label = f"{(today - timedelta(days=6)).strftime('%m/%d')}–{today.strftime('%m/%d')}"

    # ── 1. Bot 数据概览 ──────────────────────────────────────────────
    bots = json.load(open(DB_PATH))
    total_bots = len(bots)
    comp_dist = Counter(b.get('competitor','unknown') for b in bots)
    week_bots = [b for b in bots if (b.get('indexedAt','') or '') >= week_start]
    week_comp = Counter(b.get('competitor','unknown') for b in week_bots)

    # 向量库
    vec_total = 0
    try:
        import chromadb
        col = chromadb.PersistentClient(VECDB_PATH).get_collection('bots')
        vec_total = col.count()
    except: pass

    coverage = round(vec_total / total_bots * 100, 1) if total_bots else 0

    # ── 2. 热门Bot ────────────────────────────────────────────────────
    def parse_chat(v):
        if not v: return 0
        s = str(v).lower().replace(',','')
        try:
            if s.endswith('m'): return int(float(s[:-1])*1e6)
            if s.endswith('k'): return int(float(s[:-1])*1e3)
            return int(float(s))
        except: return 0

    top_bots = sorted(bots, key=lambda b: parse_chat(b.get('chatCount',0)), reverse=True)[:5]

    # ── 3. 新增Bot的Tag分布 ──────────────────────────────────────────
    week_tags = Counter()
    for b in week_bots:
        for t in (b.get('tags') or []):
            if isinstance(t, str) and t.strip():
                week_tags[t.strip()] += 1
    top_week_tags = week_tags.most_common(10)

    # ── 4. SW关键词排名 ───────────────────────────────────────────────
    sw_items = json.load(open(SW_KW_PATH)).get('data', [])
    sw_by_comp = {}
    for it in sw_items:
        d = it.get('domain','')
        comp = DOMAIN_MAP.get(d)
        if comp:
            sw_by_comp[comp] = {
                'rank': it['rank'],
                'clicks': it['clicks'],
                'share': it.get('share', 0),
                'change': float(it.get('change', 0) or 0),
            }
    emochi_sw = sw_by_comp.get('emochi', {})

    # ── 4.5 新势力：高涨幅新兴竞品 + 产品画像 ────────────────────────
    KNOWN_COMPS = set(DOMAIN_MAP.values()) | {'reddit.com','youtube.com','google.com','apple.com','perchance.org'}
    rising_newcomers = []
    for it in sw_items:
        d = it.get('domain','')
        chg = float(it.get('change', 0) or 0)
        # 涨幅 > 50%，不在主要竞品里，有实际点击量
        if chg > 50 and it.get('clicks',0) > 100 and d not in DOMAIN_MAP and d not in KNOWN_COMPS:
            rising_newcomers.append({
                'domain': d,
                'clicks': it.get('clicks',0),
                'rank': it.get('rank',0),
                'change': chg,
                'share': it.get('share',0),
            })
    rising_newcomers.sort(key=lambda x: -x['change'])

    # 加载已有的站点画像（竞品网站分析结果）
    PROFILES_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/social/site_profiles.json'
    site_profiles = {}
    try: site_profiles = json.load(open(PROFILES_PATH))
    except: pass

    # 为新势力匹配画像（有就用，没有就用域名）
    for nc in rising_newcomers:
        domain = nc['domain']
        profile = site_profiles.get(domain, {})
        nc['positioning'] = profile.get('positioning', '')
        nc['summary'] = profile.get('summary', '')
        nc['tags'] = profile.get('tags', [])
        nc['title'] = profile.get('title', domain)

    # ── 5. 投放强度排行 ───────────────────────────────────────────────
    ad_data = []
    for f in os.listdir(AG_DIR):
        if not f.endswith('_overview.json'): continue
        try:
            d = json.load(open(AG_DIR + f))
            ov = d.get('overview', {})
            ad_data.append({
                'competitor': d.get('competitor', f.replace('_overview.json','')),
                'total_ads': ov.get('total_ads', 0) or 0,
                'last_7d_ads': ov.get('last_7d_ads', 0) or 0,
                'trend': ov.get('last_7d_ads_pct', 0) or 0,
            })
        except: pass
    ad_data.sort(key=lambda x: -x['total_ads'])

    # ── 6. AI 分析 ────────────────────────────────────────────────────
    sw_summary = '\n'.join(
        f'  {c}: #{v["rank"]} {v["clicks"]:,}点击 {v["share"]}% 份额 环比{v["change"]:+.1f}%'
        for c, v in sorted(sw_by_comp.items(), key=lambda x: x[1]['rank'])
    )
    ad_summary = '\n'.join(
        f'  {d["competitor"]}: 累计{d["total_ads"]:,}广告 近7天{d["last_7d_ads"]:,}条 趋势{d["trend"]:+.1f}%'
        for d in ad_data[:6]
    )
    top_week_tag_str = ', '.join(f'{t}({c})' for t, c in top_week_tags[:8])

    rising_summary = '\n'.join(
        f'  {nc["domain"]}: 排名#{nc["rank"]} 点击{nc["clicks"]:,} 涨幅{nc["change"]:+.1f}% | {nc["positioning"] or "未知定位"}'
        for nc in rising_newcomers[:5]
    ) or '  本周无显著新势力'

    prompt = f"""你是 emochi 产品团队的竞品情报分析师，正在生成本周（{week_label}）竞品周报。

## 本周数据快照
- 竞品Bot库总量: {total_bots:,}（本周新增 {len(week_bots):,}）
- 向量库收录: {vec_total:,} 条（覆盖率 {coverage}%）
- 涉及竞品: {len(comp_dist)} 个

## 本周新增Bot最多的竞品
{chr(10).join(f'  {c}: +{n}个' for c,n in week_comp.most_common(5))}

## 搜索流量格局（"ai roleplay" 关键词）
{sw_summary}

## 投放强度排行
{ad_summary}

## 本周热门Tag（新入库Bot）
{top_week_tag_str}

## emochi 当前位置
- 搜索排名: #{emochi_sw.get("rank","未上榜")} | 点击: {emochi_sw.get("clicks",0):,} | 份额: {emochi_sw.get("share",0)}% | 环比: {emochi_sw.get("change",0):+.1f}%

## 本周新势力预警（搜索涨幅 >50% 的新兴产品）
{rising_summary}

---
请生成一份专业的竞品周报（中文），包含：

### 📌 本周核心发现（3条最重要的洞察，每条2-3句）

### 📊 行业动态摘要（搜索流量、投放、内容各一段）

### 🚨 新势力预警（本周涨势最猛的新兴竞品是谁，他们的产品定位是什么，对 emochi 的威胁程度如何）

### 🎯 emochi 竞争位置评估（现在处于什么位置，优势和压力各是什么）

### ⚡ 下周行动建议（3条具体可执行的建议，针对 emochi 产品/运营/内容团队）

语气专业简洁，每部分控制在3-5句。"""

    ai_result = call_llm(prompt, max_tokens=1400)

    # ── 7. 组装 HTML ──────────────────────────────────────────────────
    # 竞品分布条形图
    max_bots = comp_dist.most_common(1)[0][1] if comp_dist else 1
    comp_bars = ''
    for comp, cnt in comp_dist.most_common(8):
        color = COMP_COLORS.get(comp, '#666')
        pct = round(cnt / max_bots * 100)
        is_emochi = comp == 'emochi'
        comp_bars += f'''<div style="display:flex;align-items:center;gap:8px;margin-bottom:5px;">
            <div style="width:80px;font-size:11px;color:{"#fff" if is_emochi else "#ccc"};font-weight:{"700" if is_emochi else "400"};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{comp}</div>
            <div style="flex:1;background:#1e2235;border-radius:3px;height:10px;overflow:hidden;">
                <div style="width:{pct}%;height:100%;background:{color};border-radius:3px;opacity:{"1" if is_emochi else "0.7"};"></div>
            </div>
            <div style="width:44px;font-size:11px;color:{color};font-weight:600;">{cnt:,}</div>
            <div style="width:44px;font-size:11px;color:#555;">+{week_comp.get(comp,0)}</div>
        </div>'''

    # SW 排名表
    sw_rows = ''
    for comp, v in sorted(sw_by_comp.items(), key=lambda x: x[1]['rank']):
        is_emochi = comp == 'emochi'
        color = COMP_COLORS.get(comp,'#666')
        chg = v['change']
        chg_color = '#00d4aa' if chg >= 0 else '#ff6b6b'
        sw_rows += f'''<tr style="border-bottom:1px solid rgba(255,255,255,0.04);{"background:rgba(255,107,157,0.06);" if is_emochi else ""}">
            <td style="padding:8px 10px;color:#555;font-size:12px;">#{v["rank"]}</td>
            <td style="padding:8px 10px;font-size:12px;color:{"#fff" if is_emochi else "#ccc"};font-weight:{"700" if is_emochi else "400"};">
                <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:{color};margin-right:6px;"></span>{comp}
            </td>
            <td style="padding:8px 10px;font-size:12px;color:#7673ff;font-weight:600;">{v["clicks"]:,}</td>
            <td style="padding:8px 10px;font-size:12px;color:#aaa;">{v["share"]}%</td>
            <td style="padding:8px 10px;font-size:12px;color:{chg_color};font-weight:600;">{chg:+.1f}%</td>
        </tr>'''

    # 投放柱状
    max_ads = ad_data[0]['total_ads'] if ad_data else 1
    ad_bars = ''
    for d in ad_data[:6]:
        color = COMP_COLORS.get(d['competitor'],'#666')
        pct = round(d['total_ads'] / max_ads * 100)
        trend = d['trend']
        trend_color = '#00d4aa' if trend >= 0 else '#ff6b6b'
        ad_bars += f'''<div style="display:flex;align-items:center;gap:8px;margin-bottom:6px;">
            <div style="width:80px;font-size:11px;color:#ccc;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{d["competitor"]}</div>
            <div style="flex:1;background:#1e2235;border-radius:3px;height:10px;overflow:hidden;">
                <div style="width:{pct}%;height:100%;background:{color};border-radius:3px;opacity:0.8;"></div>
            </div>
            <div style="width:50px;font-size:11px;color:#8b8e9f;text-align:right;">{d["total_ads"]//1000}K</div>
            <div style="width:46px;font-size:11px;color:{trend_color};text-align:right;">{trend:+.1f}%</div>
        </div>'''

    # Top Bot 列表
    top_bot_html = ''
    for i, b in enumerate(top_bots):
        chat = parse_chat(b.get('chatCount',0))
        comp = b.get('competitor','')
        color = COMP_COLORS.get(comp,'#666')
        av = b.get('avatar','')
        chat_str = f'{round(chat/1e6,1)}M' if chat >= 1e6 else f'{chat//1000}K'
        top_bot_html += f'''<div style="display:flex;align-items:center;gap:10px;padding:6px 0;border-bottom:1px solid rgba(255,255,255,0.04);">
            <div style="width:20px;font-size:11px;color:#555;text-align:center;">{i+1}</div>
            {f'<img src="{av}" style="width:28px;height:28px;border-radius:6px;object-fit:cover;" onerror="this.style.display=\'none\'">' if av else ''}
            <div style="flex:1;min-width:0;">
                <div style="font-size:12px;color:#e0e0e0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{b.get("name","—")}</div>
                <div style="font-size:10px;color:{color};">{comp}</div>
            </div>
            <div style="font-size:12px;color:#7673ff;font-weight:600;">{chat_str}</div>
        </div>'''

    # Tag 词云
    tag_pills = ''.join(
        f'<span style="background:rgba(118,115,255,{0.08+i*0.01:.2f});border:1px solid rgba(118,115,255,{0.15+i*0.02:.2f});border-radius:20px;padding:3px 10px;font-size:11px;color:#a0a0ff;margin:2px;display:inline-block;">{t} <b>{c}</b></span>'
        for i, (t, c) in enumerate(top_week_tags[:10])
    )

    ai_html = ai_result.replace('\n### ','<h4 style="color:#e0e0e0;margin:18px 0 8px;font-size:14px;">').replace('### ','<h4 style="color:#e0e0e0;margin:14px 0 6px;font-size:14px;">').replace('\n','<br>')

    # 新势力预警板块 HTML
    newcomer_html = ''
    if rising_newcomers:
        cards = ''
        for nc in rising_newcomers[:4]:
            chg_color = '#ff6b6b' if nc['change'] > 100 else '#ff9f43'
            tag_pills = ''.join(
                f'<span style="background:rgba(255,255,255,0.07);border-radius:4px;padding:1px 7px;font-size:10px;color:#8b8e9f;margin:2px;">{t}</span>'
                for t in nc.get('tags',[])[:3]
            )
            cards += f'''<div style="background:rgba(255,107,107,0.05);border:1px solid rgba(255,107,107,0.15);border-radius:12px;padding:14px;flex:1;min-width:200px;">
                <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;">
                    <span style="font-size:13px;font-weight:700;color:#fff;">{nc["title"]}</span>
                    <span style="font-size:12px;color:{chg_color};font-weight:700;">{nc["change"]:+.1f}%</span>
                </div>
                <div style="font-size:11px;color:#8b8e9f;margin-bottom:6px;">排名#{nc["rank"]} · {nc["clicks"]:,}点击 · {nc["share"]}%份额</div>
                {f'<div style="font-size:12px;color:#e0e0e0;line-height:1.5;margin-bottom:6px;">{nc["positioning"]}</div>' if nc.get("positioning") else ''}
                {f'<div style="font-size:11px;color:#8b8e9f;line-height:1.5;">{nc["summary"][:100]}...</div>' if nc.get("summary") else ''}
                <div style="margin-top:6px;">{tag_pills}</div>
            </div>'''
        newcomer_html = f'''<div style="margin-bottom:20px;">
  <div style="font-size:10px;color:#ff9f43;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:12px;">🚨 新势力预警 · 本周搜索涨幅 &gt;50% 的新兴产品</div>
  <div style="display:flex;gap:12px;flex-wrap:wrap;">{cards}</div>
</div>'''

    body = f'''<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">

<!-- 周报头部 -->
<div style="background:linear-gradient(135deg,rgba(118,115,255,0.12),rgba(255,107,157,0.08));border:1px solid rgba(118,115,255,0.2);border-radius:16px;padding:20px;margin-bottom:20px;">
  <div style="font-size:11px;color:#8b8e9f;text-transform:uppercase;letter-spacing:2px;margin-bottom:6px;">谛听情报系统 · 竞品周报</div>
  <div style="font-size:22px;font-weight:800;color:#fff;margin-bottom:4px;">{week_label} 竞品周报</div>
  <div style="font-size:12px;color:#8b8e9f;">涵盖 {len(comp_dist)} 个竞品 · {total_bots:,} 个角色 · {len(week_bots):,} 本周新增</div>
</div>

<!-- 数字概览 -->
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px;">
  <div style="background:rgba(118,115,255,0.1);border:1px solid rgba(118,115,255,0.2);border-radius:12px;padding:14px;text-align:center;">
    <div style="font-size:24px;font-weight:800;color:#7673ff;">{total_bots:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">Bot 总量</div>
    <div style="font-size:11px;color:#00d4aa;margin-top:2px;">+{len(week_bots):,} 本周</div>
  </div>
  <div style="background:rgba(0,212,170,0.08);border:1px solid rgba(0,212,170,0.2);border-radius:12px;padding:14px;text-align:center;">
    <div style="font-size:24px;font-weight:800;color:#00d4aa;">{vec_total:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">向量化</div>
    <div style="font-size:11px;color:#8b8e9f;margin-top:2px;">覆盖 {coverage}%</div>
  </div>
  <div style="background:rgba(255,159,67,0.08);border:1px solid rgba(255,159,67,0.2);border-radius:12px;padding:14px;text-align:center;">
    <div style="font-size:24px;font-weight:800;color:#ff9f43;">#{emochi_sw.get("rank","—")}</div>
    <div style="font-size:10px;color:#8b8e9f;">emochi 搜索排名</div>
    <div style="font-size:11px;color:#00d4aa;margin-top:2px;">{emochi_sw.get("change",0):+.1f}%</div>
  </div>
  <div style="background:rgba(255,107,157,0.08);border:1px solid rgba(255,107,157,0.2);border-radius:12px;padding:14px;text-align:center;">
    <div style="font-size:24px;font-weight:800;color:#ff6b9d;">{emochi_sw.get("clicks",0):,}</div>
    <div style="font-size:10px;color:#8b8e9f;">emochi 月搜索点击</div>
    <div style="font-size:11px;color:#8b8e9f;margin-top:2px;">{emochi_sw.get("share",0)}% 份额</div>
  </div>
</div>

<!-- AI 核心洞察 -->
<div style="background:rgba(255,255,255,0.02);border-radius:14px;padding:18px;margin-bottom:20px;border:1px solid rgba(255,255,255,0.06);">
  {ai_html}
</div>

<!-- 竞品Bot分布 -->
<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:20px;">
  <div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;">
    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:12px;">🤖 竞品Bot分布 <span style="font-weight:400;color:#555;">（右列=本周新增）</span></div>
    {comp_bars}
  </div>
  <div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;">
    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:12px;">🏆 热度 Top Bot</div>
    {top_bot_html}
  </div>
</div>

<!-- 新势力预警 -->
{newcomer_html}

<!-- 搜索排名 -->
<div style="background:rgba(255,255,255,0.03);border-radius:12px;overflow:hidden;margin-bottom:20px;">
  <div style="padding:14px 16px;border-bottom:1px solid rgba(255,255,255,0.06);">
    <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;">🔍 "ai roleplay" 搜索竞争格局</div>
  </div>
  <table style="width:100%;border-collapse:collapse;">
    <thead><tr style="background:rgba(255,255,255,0.02);">
      <th style="padding:8px 10px;text-align:left;color:#555;font-size:10px;">排名</th>
      <th style="padding:8px 10px;text-align:left;color:#555;font-size:10px;">竞品</th>
      <th style="padding:8px 10px;text-align:left;color:#555;font-size:10px;">月点击</th>
      <th style="padding:8px 10px;text-align:left;color:#555;font-size:10px;">份额</th>
      <th style="padding:8px 10px;text-align:left;color:#555;font-size:10px;">环比</th>
    </tr></thead>
    <tbody>{sw_rows}</tbody>
  </table>
</div>

<!-- 投放强度 -->
<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;margin-bottom:20px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:12px;">📡 投放强度 TOP 6 <span style="font-weight:400;color:#555;">（右列=近7天趋势）</span></div>
  {ad_bars}
</div>

<!-- 本周新增Tag -->
<div style="background:rgba(255,255,255,0.03);border-radius:12px;padding:16px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:10px;">🏷️ 本周新增Bot热门Tag</div>
  <div style="display:flex;flex-wrap:wrap;">{tag_pills}</div>
</div>

</div>'''

    subject = f'📋 谛听周报 · {week_label} AI角色扮演竞品情报'
    preview = f'新增{len(week_bots):,} bots | emochi搜索#{emochi_sw.get("rank","—")} | polybuzz排名涨{sw_by_comp.get("polybuzz",{}).get("change",0):+.1f}%'
    push_inbox(subject, body, preview)
    print(f'[weekly] ✅ 完成，耗时 {round(time.time()-start,1)}s')


if __name__ == '__main__':
    run_weekly()
