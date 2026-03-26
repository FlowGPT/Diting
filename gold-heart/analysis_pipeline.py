#!/usr/bin/env python3
"""
analysis_pipeline.py — 竞品入库后自动分析管线

触发方式：由 service.py 的 _post_job_hook 调用
  python3 analysis_pipeline.py --competitor talkie --since 2026-03-19

分析内容：
  1. 推荐算法逻辑 & 内容画像
  2. 用户画像推断
  3. 与 emochi 垂类重叠分析（向量库）
  4. 行业横向对比（其他竞品数据）
  5. Reddit 社群交叉分析
  6. AppGrowing 投放交叉分析
  → 结果写入 inbox.json（站内信）
"""

import argparse, json, os, sys, time
from datetime import datetime, timezone
from collections import Counter
from pathlib import Path

# ── 路径配置 ────────────────────────────────────────────────────────────────
DB_PATH      = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
INBOX_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
VECDB_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
AG_DIR       = '/Users/cuishijie/.openclaw/workspace/diting/resources/appgrowing/'
REDDIT_TABLE = '/Users/cuishijie/.openclaw/workspace/diting/resources/social/reddit_posts.json'
VENV_PY      = '/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3'
COLLECTION   = 'bots'

OPENROUTER_KEY = os.environ.get('OPENROUTER_API_KEY', '')
AI_MODEL       = 'google/gemini-2.0-flash-001'

EMOCHI_COMP = 'emochi'

# ── OpenRouter LLM 调用 ─────────────────────────────────────────────────────
def call_llm(prompt: str, max_tokens: int = 1200) -> str:
    import urllib.request, urllib.error
    payload = json.dumps({
        'model': AI_MODEL,
        'max_tokens': max_tokens,
        'messages': [{'role': 'user', 'content': prompt}]
    }).encode()
    req = urllib.request.Request(
        'https://openrouter.ai/api/v1/chat/completions',
        data=payload,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {OPENROUTER_KEY}',
            'HTTP-Referer': 'https://diting.local',
            'X-Title': 'Diting Analysis',
        },
        method='POST'
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            resp = json.loads(r.read())
            return resp['choices'][0]['message']['content'].strip()
    except Exception as e:
        return f'[AI 调用失败: {e}]'


# ── 数据加载工具 ─────────────────────────────────────────────────────────────
def load_db():
    with open(DB_PATH) as f:
        return json.load(f)

def load_inbox():
    if os.path.exists(INBOX_PATH):
        with open(INBOX_PATH) as f:
            return json.load(f)
    return []

def save_inbox(msgs):
    tmp = INBOX_PATH + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(msgs, f, ensure_ascii=False, indent=2)
    os.replace(tmp, INBOX_PATH)

def push_inbox(subject: str, body: str, preview: str = ''):
    msgs = load_inbox()
    new_id = max((m.get('id', 0) for m in msgs), default=0) + 1
    msgs.insert(0, {
        'id': new_id,
        'subject': subject,
        'preview': preview or body[:80].replace('\n', ' '),
        'time': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'unread': True,
        'body': body,
    })
    save_inbox(msgs)
    print(f'[inbox] 写入站内信: {subject}')


# ── 1. 内容画像 + 推荐算法逻辑 ───────────────────────────────────────────────
def parse_chat(v) -> int:
    """兼容 '12.5m' / '300k' / 12345 / None"""
    if not v:
        return 0
    s = str(v).lower().strip().replace(',', '')
    try:
        if s.endswith('m'):
            return int(float(s[:-1]) * 1_000_000)
        if s.endswith('k'):
            return int(float(s[:-1]) * 1_000)
        return int(float(s))
    except:
        return 0

def analyze_content_profile(bots: list[dict], competitor: str) -> dict:
    tag_counter = Counter()
    chat_by_tag = {}
    for b in bots:
        for t in extract_tags(b):
            if t:
                tag_counter[t] += 1
                chat_by_tag[t] = chat_by_tag.get(t, 0) + parse_chat(b.get('chatCount', 0))

    top_tags = tag_counter.most_common(20)
    # 按热度加权 tag
    hot_tags = sorted(chat_by_tag.items(), key=lambda x: -x[1])[:15]

    # 对话量分布
    chats = sorted([parse_chat(b.get('chatCount', 0)) for b in bots], reverse=True)
    total_chat = sum(chats)
    top10_chat = sum(chats[:10])

    return {
        'total': len(bots),
        'top_tags': top_tags,
        'hot_tags': hot_tags,
        'chat_concentration': round(top10_chat / total_chat * 100, 1) if total_chat else 0,
        'avg_chat': int(total_chat / len(bots)) if bots else 0,
        'total_chat': total_chat,
    }


# ── 2. 用户画像 ───────────────────────────────────────────────────────────────
def analyze_user_profile(profile: dict, competitor: str) -> str:
    top_tags_str = ', '.join(f"{t}({c})" for t, c in profile['top_tags'][:15])
    hot_tags_str = ', '.join(f"{t}({c//1000}K)" for t, c in profile['hot_tags'][:10])

    prompt = f"""你是 AI 角色扮演产品的竞品分析师。

竞品: {competitor}
Bot 总数: {profile['total']}
数量 Top 标签: {top_tags_str}
热度 Top 标签（按对话量）: {hot_tags_str}
前10个 Bot 占总对话量: {profile['chat_concentration']}%
平均对话量: {profile['avg_chat']:,}

请分析：
1. **推荐算法逻辑推断**：从标签分布和热度分布，推断该竞品的内容推荐可能倾向什么类型？头部效应明显吗？
2. **用户画像**：核心用户群是谁？年龄/性别/兴趣偏好？
3. **内容策略**：该竞品在内容上有什么差异化策略？

用中文回答，每条控制在3-5句话，要有洞察，不要废话。"""

    return call_llm(prompt, max_tokens=800)


# ── 3. 与 emochi 垂类重叠分析 ─────────────────────────────────────────────────
def analyze_overlap_with_emochi(new_bots: list[dict], competitor: str) -> dict:
    try:
        import chromadb
        import numpy as np
        from sentence_transformers import SentenceTransformer

        client = chromadb.PersistentClient(VECDB_PATH)
        col = client.get_collection(COLLECTION)

        # 拉取 emochi 所有 bot 的 embedding
        all_r = col.get(limit=col.count(), include=['embeddings', 'metadatas'])
        emochi_idx = [i for i, m in enumerate(all_r['metadatas']) if m.get('competitor') == EMOCHI_COMP]
        if not emochi_idx:
            return {'error': 'emochi 数据不足'}

        emochi_embs = np.array([all_r['embeddings'][i] for i in emochi_idx])
        emochi_tags = Counter()
        for i in emochi_idx:
            for t in (all_r['metadatas'][i].get('tags') or '').split(','):
                if t.strip():
                    emochi_tags[t.strip()] += 1

        # 对新 bot 做向量相似度查询
        model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
        overlaps = []
        gaps = []

        for b in new_bots[:200]:  # 限制数量避免超时
            text = f"{b.get('name','')} {' '.join(b.get('tags',[]))}"
            emb = model.encode([text])[0]
            emb_norm = emb / (np.linalg.norm(emb) + 1e-8)
            emochi_norm = emochi_embs / (np.linalg.norm(emochi_embs, axis=1, keepdims=True) + 1e-8)
            sims = emochi_norm @ emb_norm
            max_sim = float(sims.max())

            if max_sim > 0.75:
                overlaps.append({'name': b.get('name'), 'sim': round(max_sim, 3),
                                 'tags': b.get('tags', [])[:3]})
            elif max_sim < 0.5:
                gaps.append({'name': b.get('name'), 'sim': round(max_sim, 3),
                             'tags': b.get('tags', [])[:3]})

        # 新 bot 的 tag 分布
        new_tags = Counter()
        for b in new_bots:
            for t in extract_tags(b):
                if t:
                    new_tags[t] += 1

        # 差异 tag（新有、emochi 少见）
        gap_tags = [(t, c) for t, c in new_tags.most_common(30)
                    if emochi_tags.get(t, 0) < 10]

        return {
            'overlap_count': len(overlaps),
            'gap_count': len(gaps),
            'overlap_rate': round(len(overlaps) / min(len(new_bots), 200) * 100, 1),
            'top_overlaps': overlaps[:5],
            'top_gaps': gaps[:5],
            'gap_tags': gap_tags[:10],  # emochi 缺失的 tag
        }
    except Exception as e:
        return {'error': str(e)}


# ── 4. 行业横向对比 ───────────────────────────────────────────────────────────
def extract_tags(b: dict) -> list[str]:
    """兼容 tags 为 list[str] 或 list[dict] 的情况"""
    raw = b.get('tags') or []
    result = []
    for t in raw:
        if isinstance(t, str) and t.strip():
            result.append(t.strip())
        elif isinstance(t, dict):
            name = t.get('name') or t.get('tag') or t.get('label') or ''
            if name:
                result.append(str(name).strip())
    return result

def analyze_industry_horizontal(new_bots: list[dict], competitor: str, all_bots: list[dict]) -> dict:
    # 新 bot 的 tag 集合
    new_tags = Counter()
    for b in new_bots:
        for t in extract_tags(b):
            new_tags[t] += 1

    # 其他竞品中相似 tag 的分布
    other_comp_data = {}
    for b in all_bots:
        comp = b.get('competitor', 'unknown')
        if comp == competitor:
            continue
        if comp not in other_comp_data:
            other_comp_data[comp] = {'tags': Counter(), 'total': 0, 'chats': 0}
        other_comp_data[comp]['total'] += 1
        other_comp_data[comp]['chats'] += parse_chat(b.get('chatCount', 0))
        for t in extract_tags(b):
            if t in new_tags:
                other_comp_data[comp]['tags'][t] += 1

    result = {}
    for comp, data in sorted(other_comp_data.items(), key=lambda x: -x[1]['total']):
        if data['tags']:
            top_shared = data['tags'].most_common(5)
            result[comp] = {
                'total_bots': data['total'],
                'total_chats': data['chats'],
                'shared_tag_count': sum(data['tags'].values()),
                'top_shared_tags': top_shared,
            }
    return result


# ── 社群表工具：upsert Reddit 帖子 ───────────────────────────────────────────
def upsert_reddit_posts(new_posts: list[dict]):
    """把新帖子 upsert 进社群表（去重，按 id）"""
    os.makedirs(os.path.dirname(REDDIT_TABLE), exist_ok=True)
    existing = {}
    if os.path.exists(REDDIT_TABLE):
        try:
            with open(REDDIT_TABLE) as f:
                for p in json.load(f):
                    if p.get('id'):
                        existing[p['id']] = p
        except: pass

    added = 0
    for p in new_posts:
        pid = p.get('id')
        if pid and pid not in existing:
            existing[pid] = p
            added += 1
        elif pid:
            existing[pid].update(p)  # 更新已有

    tmp = REDDIT_TABLE + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(list(existing.values()), f, ensure_ascii=False, indent=2)
    os.replace(tmp, REDDIT_TABLE)
    return added, len(existing)


# ── 5. Reddit 社群交叉分析 ────────────────────────────────────────────────────
def analyze_reddit_cross(new_bots: list[dict], competitor: str) -> dict:
    # 从社群表读取（统一数据源）
    if not os.path.exists(REDDIT_TABLE):
        return {'error': '无 Reddit 社群数据，请先运行 Reddit 爬虫'}

    try:
        with open(REDDIT_TABLE) as f:
            all_posts = json.load(f)
    except Exception as e:
        return {'error': str(e)}

    if not all_posts:
        return {'error': '社群表为空'}

    # bot 名称集合
    bot_names = {b.get('name', '').lower() for b in new_bots if b.get('name')}
    bot_tags  = {t.lower() for b in new_bots for t in extract_tags(b)}

    # 匹配帖子
    matched = []
    for post in all_posts:
        text = (post.get('title', '') + ' ' + post.get('selftext', '')).lower()
        hits = [n for n in bot_names if n and n in text]
        tag_hits = [t for t in list(bot_tags)[:50] if t and t in text]
        if hits or tag_hits:
            matched.append({
                'title': post.get('title', '')[:80],
                'score': post.get('score', 0),
                'subreddit': post.get('subreddit', ''),
                'permalink': post.get('permalink', ''),
                'bot_hits': hits[:3],
                'tag_hits': tag_hits[:3],
                'created_at': post.get('created_at', ''),
            })

    # 按分数排序
    matched.sort(key=lambda x: -x['score'])

    # 高频提及词
    from collections import Counter
    word_counter = Counter()
    for post in all_posts:
        text = (post.get('title', '') + ' ' + post.get('selftext', '')).lower()
        for tag in bot_tags:
            if tag and len(tag) > 3 and tag in text:
                word_counter[tag] += 1

    return {
        'total_posts_scanned': len(all_posts),
        'matched_posts': len(matched),
        'top_matches': matched[:8],
        'trending_tags_in_reddit': word_counter.most_common(10),
    }


# ── 6. AppGrowing 投放交叉分析 ───────────────────────────────────────────────
def analyze_adspend_cross(profile: dict, competitor: str) -> dict:
    ag_file = os.path.join(AG_DIR, f'{competitor}_overview.json')
    emochi_file = os.path.join(AG_DIR, f'{EMOCHI_COMP}_overview.json')

    result = {}

    for comp, fpath in [(competitor, ag_file), (EMOCHI_COMP, emochi_file)]:
        if not os.path.exists(fpath):
            result[comp] = {'error': '无投放数据'}
            continue
        try:
            with open(fpath) as f:
                ov = json.load(f)
            overview = ov.get('overview') or ov  # 兼容两种结构
            # 地区
            regions = ov.get('region_breakdown') or []
            top_countries = [r.get('region') or r.get('country','') for r in regions[:5]]
            # 媒体
            media = ov.get('media_breakdown') or []
            top_media = [m.get('media','') for m in media[:5]]
            # 素材格式
            creative_types = ov.get('creative_types') or ov.get('creative_ratio') or {}
            result[comp] = {
                'ad_count': overview.get('total_ads', 0),
                'last_7d_ads': overview.get('last_7d_ads', 0),
                'last_7d_trend': overview.get('last_7d_ads_pct', 0),
                'regions_count': overview.get('regions_count', 0),
                'top_countries': top_countries,
                'top_media': top_media,
                'creative_types': creative_types,
                'period': ov.get('period', ''),
            }
        except Exception as e:
            result[comp] = {'error': str(e)}

    return result


# ── AI 综合总结 ───────────────────────────────────────────────────────────────
def ai_summary(competitor: str, profile: dict, user_profile_text: str,
               overlap: dict, horizontal: dict, reddit: dict, adspend: dict) -> str:

    # 构建数据摘要
    gap_tags = ', '.join(f"{t}({c})" for t, c in overlap.get('gap_tags', [])[:8])
    reddit_matches = reddit.get('matched_posts', 0)
    reddit_trending = ', '.join(t for t, _ in reddit.get('trending_tags_in_reddit', [])[:8])

    comp_ad = adspend.get(competitor, {})
    emochi_ad = adspend.get(EMOCHI_COMP, {})

    horiz_summary = []
    for comp, data in list(horizontal.items())[:5]:
        if 'error' not in data:
            horiz_summary.append(
                f"{comp}(共{data['total_bots']}个bot，与本次新增共享标签{data['shared_tag_count']}次)"
            )

    def fmt_ad(ad):
        if 'error' in ad:
            return f"数据缺失({ad['error']})"
        return (f"总广告量 {ad.get('ad_count',0):,}，"
                f"近7天 {ad.get('last_7d_ads',0):,} 条（趋势 {ad.get('last_7d_trend',0):+.1f}%），"
                f"覆盖 {ad.get('regions_count',0)} 个地区，"
                f"主要媒体: {', '.join(ad.get('top_media',[])[:3]) or '未知'}，"
                f"主要市场: {', '.join(ad.get('top_countries',[])[:3]) or '未知'}")

    prompt = f"""你是 AI 角色扮演产品 emochi 的竞品分析师，正在分析竞品 {competitor} 最新入库的 {profile['total']} 个 bot。

## 用户画像与内容画像分析
{user_profile_text}

## emochi 垂类重叠
- 与 emochi 高度相似（>75%）的 bot：{overlap.get('overlap_count', 0)} 个（{overlap.get('overlap_rate', 0)}%）
- 与 emochi 差异明显（<50%）的 bot：{overlap.get('gap_count', 0)} 个
- {competitor} 独有、emochi 缺失的标签：{gap_tags or '无明显差异'}

## 行业横向（其他竞品是否有类似内容）
{chr(10).join(horiz_summary) or '无数据'}

## Reddit 社群信号
- 扫描帖子：{reddit.get('total_posts_scanned', 0)} 条
- 与新入库 bot 相关：{reddit_matches} 条
- 社群热议标签：{reddit_trending or '无'}

## 投放数据对比（AppGrowing 数据）
- {competitor}：{fmt_ad(comp_ad)}
- emochi：{fmt_ad(emochi_ad)}

---
请输出以下分析（中文，简洁有洞察）：

### 1. 对 emochi 产品内容的补充建议
（基于 {competitor} 独有标签，哪些垂类是 emochi 可以考虑补充的？）

### 2. 用户运营启示
（{competitor} 的用户画像与 emochi 有何差异？emochi 可以抢哪部分用户？）

### 3. 投放策略建议
（结合投放数据和内容画像，emochi 在哪些品类/市场可以加大投放？）

### 4. 社群洞察
（Reddit 信号对内容策略有什么参考价值？）

每部分3-5句，要有具体数据支撑，不要空话。"""

    return call_llm(prompt, max_tokens=1200)


# ── 主流程 ────────────────────────────────────────────────────────────────────
SKIP_COMPETITORS = {'emochi'}  # 自己产品，不发竞品分析站内信

def run_pipeline(competitor: str, since: str):
    if competitor in SKIP_COMPETITORS:
        print(f'[pipeline] 跳过自有产品: {competitor}')
        return
    print(f'\n[pipeline] 开始分析竞品: {competitor} (since={since})')
    start = time.time()

    # 加载数据
    all_bots = load_db()
    new_bots = [b for b in all_bots
                if b.get('competitor') == competitor
                and (b.get('indexedAt', '') or '') >= since]

    if not new_bots:
        print(f'[pipeline] 无新 bot（{competitor} since={since}），跳过')
        return

    print(f'[pipeline] 本次新增 bot: {len(new_bots)} 个')

    # ── 各模块分析 ────
    print('[1/6] 内容画像...')
    profile = analyze_content_profile(new_bots, competitor)

    print('[2/6] 用户画像（AI）...')
    user_profile_text = analyze_user_profile(profile, competitor)

    print('[3/6] emochi 垂类重叠...')
    overlap = analyze_overlap_with_emochi(new_bots, competitor)

    print('[4/6] 行业横向对比...')
    horizontal = analyze_industry_horizontal(new_bots, competitor, all_bots)

    print('[5/6] Reddit 社群交叉...')
    reddit = analyze_reddit_cross(new_bots, competitor)

    print('[6/6] 投放数据交叉...')
    adspend = analyze_adspend_cross(profile, competitor)

    print('[AI] 综合总结...')
    summary = ai_summary(competitor, profile, user_profile_text,
                          overlap, horizontal, reddit, adspend)

    elapsed = round(time.time() - start, 1)

    # ── 组装 HTML 站内信 ────
    top_tags_html = ''.join(
        f'<span style="background:rgba(118,115,255,0.15);border:1px solid rgba(118,115,255,0.2);'
        f'border-radius:12px;padding:2px 8px;font-size:11px;color:#a0a0ff;margin:2px;display:inline-block;">'
        f'{t} <b>{c}</b></span>'
        for t, c in profile['top_tags'][:15]
    )

    gap_tags_html = ''.join(
        f'<span style="background:rgba(0,212,170,0.12);border:1px solid rgba(0,212,170,0.25);'
        f'border-radius:12px;padding:2px 8px;font-size:11px;color:#00d4aa;margin:2px;display:inline-block;">'
        f'{t} <b>{c}</b></span>'
        for t, c in overlap.get('gap_tags', [])[:10]
    )

    reddit_html = ''
    for p in reddit.get('top_matches', [])[:5]:
        reddit_html += (
            f'<div style="padding:6px 0;border-bottom:1px solid rgba(255,255,255,0.05);">'
            f'<a href="{p["permalink"]}" target="_blank" style="color:#7673ff;font-size:12px;">{p["title"]}</a>'
            f'<span style="color:#555;font-size:11px;margin-left:8px;">↑{p["score"]} r/{p["subreddit"]}</span>'
            f'</div>'
        )

    summary_html = summary.replace('\n### ', '<h4 style="color:#e0e0e0;margin:16px 0 6px;">').replace('### ', '<h4 style="color:#e0e0e0;margin:16px 0 6px;">').replace('\n', '<br>')

    body = f"""
<div style="font-family:-apple-system,sans-serif;color:#ccc;line-height:1.6;">

<div style="background:rgba(118,115,255,0.1);border:1px solid rgba(118,115,255,0.2);border-radius:12px;padding:14px;margin-bottom:16px;">
  <div style="display:flex;gap:24px;flex-wrap:wrap;">
    <div><div style="font-size:22px;font-weight:800;color:#7673ff;">{len(new_bots)}</div><div style="font-size:11px;color:#8b8e9f;">新增 Bot</div></div>
    <div><div style="font-size:22px;font-weight:800;color:#ff9f43;">{profile['avg_chat']:,}</div><div style="font-size:11px;color:#8b8e9f;">平均对话量</div></div>
    <div><div style="font-size:22px;font-weight:800;color:#00d4aa;">{overlap.get('overlap_rate',0)}%</div><div style="font-size:11px;color:#8b8e9f;">与 emochi 重叠率</div></div>
    <div><div style="font-size:22px;font-weight:800;color:#ff6b9d;">{reddit.get('matched_posts',0)}</div><div style="font-size:11px;color:#8b8e9f;">Reddit 相关帖</div></div>
    <div><div style="font-size:22px;font-weight:800;color:#a29bfe;">{elapsed}s</div><div style="font-size:11px;color:#8b8e9f;">分析耗时</div></div>
  </div>
</div>

<h3 style="color:#fff;margin:0 0 8px;">📌 热门标签</h3>
<div style="margin-bottom:16px;">{top_tags_html}</div>

<h3 style="color:#fff;margin:0 0 8px;">🟢 emochi 可补充垂类</h3>
<div style="margin-bottom:16px;">{gap_tags_html or '<span style="color:#555;">无明显差异</span>'}</div>

<h3 style="color:#fff;margin:0 0 8px;">💬 Reddit 相关帖子</h3>
<div style="margin-bottom:16px;">{reddit_html or '<span style="color:#555;">无相关帖子</span>'}</div>

<h3 style="color:#fff;margin:0 0 12px;">🤖 AI 综合分析</h3>
<div style="background:rgba(255,255,255,0.03);border-radius:10px;padding:14px;">
{summary_html}
</div>

</div>"""

    subject = f'🔍 竞品分析: {competitor} — 新增 {len(new_bots)} bots（{since}）'
    preview = f'emochi重叠率 {overlap.get("overlap_rate",0)}% | 可补充垂类 {len(overlap.get("gap_tags",[]))} 个 | Reddit相关 {reddit.get("matched_posts",0)} 帖'

    push_inbox(subject, body, preview)
    print(f'[pipeline] ✅ 完成，耗时 {elapsed}s')


# ── CLI ───────────────────────────────────────────────────────────────────────
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--competitor', required=True)
    parser.add_argument('--since', required=True, help='日期前缀，如 2026-03-19')
    args = parser.parse_args()
    run_pipeline(args.competitor, args.since)
