#!/usr/bin/env python3
"""
material_analysis_pipeline.py — 素材入库后自动分析管线

触发方式：
  python3 material_analysis_pipeline.py --competitor polybuzz

分析内容：
  1. 素材类型基础分析（格式/时长/渠道分布）
  2. 补充竞品用户画像（素材语言/市场/内容风格推断）
  3. 素材 × Bot 内容共振（hook vs 热门tag）
  4. 素材 × 流量时间线对比
  5. 素材竞争力评分（爆款识别）
  6. 与 emochi 素材差异点
  → 结果写入 inbox.json（站内信）+ 历史存档
"""

import argparse, json, os, sys, time
from datetime import datetime
from collections import Counter, defaultdict

PIPIADS_DIR    = '/Users/cuishijie/.openclaw/workspace/diting/resources/pipiads/'
AG_MAT_DIR     = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/materials/'
DB_PATH        = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
MARKET_PATH    = '/Users/cuishijie/.openclaw/workspace/diting/resources/market/market_trend.json'
INBOX_PATH     = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
MAT_HIST_DIR   = '/Users/cuishijie/.openclaw/workspace/diting/resources/mat_analysis/'
OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')
AI_MODEL       = 'google/gemini-2.0-flash-001'
EMOCHI_COMP    = 'emochi'

COMP_ICONS = {
    'polybuzz':'🟣','emochi':'🩷','joyland':'🟢','talkie':'🟠',
    'crushon':'🔴','spicychat':'🌶️','characterai':'⚡','seaart':'🎨',
}


# ── LLM ──────────────────────────────────────────────────────────────────────
def call_llm(prompt: str, max_tokens=1000) -> str:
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
        return f'[AI 失败: {e}]'


# ── 数据加载 ──────────────────────────────────────────────────────────────────
def load_materials(competitor: str) -> tuple[list, list]:
    """加载 pipiads + appgrowing 素材，返回 (pipiads_list, ag_list)"""
    pipi, ag = [], []

    # pipiads
    fp = PIPIADS_DIR + f'{competitor}_ads_all.json'
    if os.path.exists(fp):
        try:
            d = json.load(open(fp))
            pipi = d.get('data', [])
        except: pass

    # appgrowing
    fa = AG_MAT_DIR + f'{competitor}_materials_all.json'
    if os.path.exists(fa):
        try:
            d = json.load(open(fa))
            ag = d.get('data', [])
        except: pass

    return pipi, ag


def load_db_bots(competitor: str) -> list:
    try:
        all_bots = json.load(open(DB_PATH))
        return [b for b in all_bots if b.get('competitor') == competitor]
    except: return []


def load_market(competitor: str) -> dict:
    domain_map = {'polybuzz':'polybuzz.ai','emochi':'emochi.com','joyland':'joyland.ai',
                  'talkie':'talkie-ai.com','crushon':'crushon.ai','characterai':'character.ai'}
    domain = domain_map.get(competitor, '')
    try:
        d = json.load(open(MARKET_PATH))
        for rec in d.get('records',[]):
            if rec.get('domain','').replace('www.','') == domain:
                return rec
    except: pass
    return {}


def push_inbox(subject: str, body: str, preview: str = ''):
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


def save_history(competitor: str, record: dict):
    month = datetime.now().strftime('%Y-%m')
    d = os.path.join(MAT_HIST_DIR, competitor)
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f'{month}.json')
    open(path,'w').write(json.dumps(record, ensure_ascii=False, indent=2))
    print(f'[mat_analysis] 历史存档: {path}')


# ── 主分析流程 ────────────────────────────────────────────────────────────────
SKIP_COMPETITORS = {'emochi'}

def run_analysis(competitor: str):
    if competitor in SKIP_COMPETITORS:
        print(f'[pipeline] 跳过自有产品: {competitor}')
        return
    print(f'\n[mat_analysis] 开始: {competitor}')
    start = time.time()

    pipi, ag = load_materials(competitor)
    bots = load_db_bots(competitor)
    market = load_market(competitor)
    emochi_pipi, emochi_ag = load_materials(EMOCHI_COMP)

    if not pipi and not ag:
        print(f'[mat_analysis] 无素材数据，跳过')
        return

    total_pipi = len(pipi)
    total_ag   = len(ag)

    # ── 1. 素材基础分析 ──────────────────────────────────────────────
    # PipiAds：格式、时长、渠道、投放天数
    def flat_region(v):
        if isinstance(v, list): return ','.join(v)
        return str(v) if v else ''
    pipi_regions = Counter(flat_region(ad.get('fetch_region')) for ad in pipi if ad.get('fetch_region'))
    pipi_buttons = Counter(ad.get('button_text','') for ad in pipi if ad.get('button_text'))
    pipi_top_plays = sorted(pipi, key=lambda x: x.get('play_count',0), reverse=True)[:5]
    pipi_hooks = [ad.get('ai_analysis_main_hook','') for ad in pipi if ad.get('ai_analysis_main_hook')]

    # AppGrowing：格式类型、媒体、地区
    ag_formats = Counter(('video' if m.get('type')==202 else 'image') for m in ag)
    ag_media = Counter()
    ag_area = Counter()
    for m in ag:
        media_val = m.get('media') or []
        if isinstance(media_val, str): media_val = [x.strip() for x in media_val.split(',') if x.strip()]
        for med in media_val:
            if med: ag_media[med] += 1
        area_val = m.get('area') or []
        if isinstance(area_val, str): area_val = [x.strip() for x in area_val.split(',') if x.strip()]
        for area in area_val:
            if area: ag_area[area] += 1

    # ── 2. 素材 × Bot 共振分析 ───────────────────────────────────────
    bot_tag_counter = Counter()
    for b in bots:
        for t in (b.get('tags') or []):
            if isinstance(t, str) and t.strip():
                bot_tag_counter[t.strip()] += 1
    top_bot_tags = [t for t, _ in bot_tag_counter.most_common(10)]

    hook_words = Counter()
    for h in pipi_hooks:
        for w in h.lower().split():
            if len(w) > 3: hook_words[w] += 1

    resonance_tags = [t for t in top_bot_tags if any(w in t.lower() or t.lower() in w
                      for w in list(hook_words.keys())[:20])]

    # ── 3. 竞争力评分（热度 × 持续天数）───────────────────────────────
    scored = []
    for ad in pipi:
        play = ad.get('play_count', 0) or 0
        days = ad.get('put_days', 1) or 1
        score = play / max(days, 1)
        scored.append({**ad, '_score': score})
    top_scored = sorted(scored, key=lambda x: x['_score'], reverse=True)[:5]

    # ── 4. 素材时间线（startDate 分布）──────────────────────────────
    monthly = defaultdict(int)
    for m in ag:
        d = (m.get('startDate') or '')[:7]
        if d: monthly[d] += 1
    peak_month = max(monthly, key=monthly.get) if monthly else '未知'

    # ── 5. emochi 对比 ────────────────────────────────────────────────
    emochi_buttons = Counter(ad.get('button_text','') for ad in emochi_pipi if ad.get('button_text'))
    emochi_hooks = [ad.get('ai_analysis_main_hook','') for ad in emochi_pipi if ad.get('ai_analysis_main_hook')][:10]
    emochi_regions = Counter(flat_region(ad.get('fetch_region')) for ad in emochi_pipi if ad.get('fetch_region'))

    # ── 6. AI 综合分析 ────────────────────────────────────────────────
    prompt = f"""你是 AI 角色扮演产品 emochi 的竞品分析师，正在分析竞品 {competitor} 的最新投放素材。

## 素材基础数据
- PipiAds 素材: {total_pipi} 条 | AppGrowing 素材: {total_ag} 条
- 主要投放市场(PipiAds): {', '.join(f'{r}({c})' for r,c in pipi_regions.most_common(5))}
- Call-to-Action 文案: {', '.join(f'"{b}"({c})' for b,c in pipi_buttons.most_common(5))}
- 素材格式(AG): 视频 {ag_formats.get('video',0)} / 图片 {ag_formats.get('image',0)}
- 投放高峰月: {peak_month}({monthly.get(peak_month,0)} 条)
- 主要媒体(AG): {', '.join(f'{m}({c})' for m,c in ag_media.most_common(5))}
- 主要地区(AG): {', '.join(f'{a}({c})' for a,c in ag_area.most_common(5))}

## Top 5 高播放素材 Hook
{chr(10).join(f'{i+1}. {ad.get("ai_analysis_main_hook","—")}' for i,ad in enumerate(pipi_top_plays))}

## Hot Bot Tags（库内 {competitor} 角色的热门标签）
{', '.join(top_bot_tags[:10])}

## Bot-素材共振点
{', '.join(resonance_tags) if resonance_tags else '未发现明显共振'}

## Web 流量参考
{f'Web点击 {int(market.get("clicks") or 0):,} 环比 {float(str(market.get('change') or 0).replace('%','')):+.1f}%' if market else '无数据'}

## emochi 对比
- emochi CTA: {', '.join(f'"{b}"({c})' for b,c in emochi_buttons.most_common(3))}
- emochi 主要市场: {', '.join(f'{r}({c})' for r,c in emochi_regions.most_common(3))}
- emochi 代表Hook: {(emochi_hooks[0] if emochi_hooks else '无')}

---
请用中文输出（每部分3-5句，有洞察不废话）：

### 🎬 素材画像
（主要素材类型、风格偏好、CTA策略、核心受众暗示）

### 👤 用户画像补充
（从素材市场、语言、内容风格推断：用户年龄/性别/使用场景/情感需求）

### 🔗 内容共振分析
（投放素材的核心 hook 和该竞品 bot 热门 tag 是否匹配，说明其内容-投放一致性）

### 🏆 爆款素材规律
（当前最具竞争力的素材有什么共同特征，什么 hook/格式最有效）

### 🆚 vs emochi 差异点
（在投放市场、CTA、内容风格上与 emochi 的差异，emochi 可以借鉴什么）"""

    ai_result = call_llm(prompt, max_tokens=1200)

    # ── 7. 历史存档 ───────────────────────────────────────────────────
    record = {
        'competitor': competitor,
        'month': datetime.now().strftime('%Y-%m'),
        'analyzed_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'total_pipi': total_pipi,
        'total_ag': total_ag,
        'top_regions': dict(pipi_regions.most_common(5)),
        'top_buttons': dict(pipi_buttons.most_common(5)),
        'ag_formats': dict(ag_formats),
        'peak_month': peak_month,
        'top_bot_tags': top_bot_tags,
        'resonance_tags': resonance_tags,
        'ai_analysis': ai_result,
    }
    save_history(competitor, record)

    # ── 8. 组装站内信 HTML ────────────────────────────────────────────
    icon = COMP_ICONS.get(competitor, '🎬')

    # Top 爆款素材卡片
    top_cards_html = ''
    for i, ad in enumerate(top_scored[:3]):
        cover = ad.get('cover','')
        hook = ad.get('ai_analysis_main_hook','') or ad.get('desc','')[:60]
        play = ad.get('play_count',0)
        days = ad.get('put_days',0)
        score = int(ad.get('_score',0))
        top_cards_html += f'''<div style="background:rgba(255,255,255,0.03);border-radius:10px;overflow:hidden;display:flex;gap:10px;margin-bottom:8px;padding:10px;">
            {f'<img src="{cover}" style="width:54px;height:54px;border-radius:6px;object-fit:cover;flex-shrink:0;" onerror="this.style.display=\'none\'">' if cover else ''}
            <div style="flex:1;min-width:0;">
                <div style="font-size:12px;color:#e0e0e0;line-height:1.4;margin-bottom:4px;">{hook[:80]}</div>
                <div style="font-size:11px;color:#555;">▶ {play:,} 播放 · 投放{days}天 · 效率分 <span style="color:#ff9f43;font-weight:700;">{score:,}</span></div>
            </div>
        </div>'''

    # 格式分布条
    total_fmt = total_ag or 1
    vid_pct = round(ag_formats.get('video',0) / total_fmt * 100)
    img_pct = 100 - vid_pct
    fmt_bar = f'''<div style="margin-bottom:14px;">
        <div style="display:flex;justify-content:space-between;font-size:11px;color:#8b8e9f;margin-bottom:4px;"><span>🎥 视频 {vid_pct}%</span><span>🖼 图片 {img_pct}%</span></div>
        <div style="background:#1e2235;border-radius:6px;height:8px;overflow:hidden;">
            <div style="width:{vid_pct}%;height:100%;background:linear-gradient(90deg,#7673ff,#ff6b9d);border-radius:6px;"></div>
        </div>
    </div>'''

    # 媒体分布
    media_html = ''.join(
        f'<span style="background:rgba(255,255,255,0.06);border-radius:6px;padding:3px 8px;font-size:11px;color:#ccc;margin:2px;">{m} <b style="color:#7673ff;">{c}</b></span>'
        for m, c in ag_media.most_common(6)
    )

    # Bot-素材共振
    resonance_html = ''.join(
        f'<span style="background:rgba(0,212,170,0.12);border:1px solid rgba(0,212,170,0.25);border-radius:20px;padding:2px 9px;font-size:11px;color:#00d4aa;margin:2px;">{t}</span>'
        for t in resonance_tags[:8]
    ) or '<span style="color:#555;font-size:12px;">未发现明显共振</span>'

    ai_html = ai_result.replace('\n### ', '<h4 style="color:#e0e0e0;margin:16px 0 6px 0;">').replace('### ', '<h4 style="color:#e0e0e0;margin:12px 0 6px 0;">').replace('\n', '<br>')

    body = f'''<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">

<!-- 数字卡片 -->
<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px;">
  <div style="background:rgba(118,115,255,0.1);border:1px solid rgba(118,115,255,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#7673ff;">{total_pipi:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">TikTok 素材</div>
  </div>
  <div style="background:rgba(0,212,170,0.08);border:1px solid rgba(0,212,170,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#00d4aa;">{total_ag:,}</div>
    <div style="font-size:10px;color:#8b8e9f;">全渠道素材</div>
  </div>
  <div style="background:rgba(255,159,67,0.08);border:1px solid rgba(255,159,67,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#ff9f43;">{peak_month}</div>
    <div style="font-size:10px;color:#8b8e9f;">投放高峰月</div>
  </div>
  <div style="background:rgba(255,107,157,0.08);border:1px solid rgba(255,107,157,0.2);border-radius:12px;padding:12px;text-align:center;">
    <div style="font-size:20px;font-weight:800;color:#ff6b9d;">{len(resonance_tags)}</div>
    <div style="font-size:10px;color:#8b8e9f;">Bot-素材共振点</div>
  </div>
</div>

<!-- 素材格式 -->
{fmt_bar}

<!-- 媒体渠道 -->
<div style="margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">📡 投放渠道（AppGrowing）</div>
  <div style="display:flex;flex-wrap:wrap;">{media_html}</div>
</div>

<!-- Bot 素材共振 -->
<div style="margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">🔗 Bot-素材内容共振点</div>
  <div style="display:flex;flex-wrap:wrap;">{resonance_html}</div>
</div>

<!-- Top 爆款素材 -->
<div style="margin-bottom:14px;">
  <div style="font-size:10px;color:#8b8e9f;text-transform:uppercase;letter-spacing:1px;font-weight:600;margin-bottom:8px;">🏆 Top 3 爆款素材（效率分排序）</div>
  {top_cards_html}
</div>

<!-- AI 分析 -->
<div style="background:rgba(255,255,255,0.02);border-radius:12px;padding:16px;">
  {ai_html}
</div>

</div>'''

    subject = f'🎬 {competitor} · 素材情报分析 {datetime.now().strftime("%Y-%m")}'
    preview = f'TikTok {total_pipi} 条 | 全渠道 {total_ag} 条 | 共振点 {len(resonance_tags)} 个 | 高峰月 {peak_month}'
    push_inbox(subject, body, preview)
    print(f'[mat_analysis] ✅ 完成，耗时 {round(time.time()-start,1)}s')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--competitor', required=True)
    args = parser.parse_args()
    run_analysis(args.competitor)
