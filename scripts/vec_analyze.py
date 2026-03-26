#!/usr/bin/env python3
"""
vec_analyze.py — Bot 垂类相似度分析
用法:
  python3 vec_analyze.py --mode diff --since 2026-03-19    # 分析某日之后新入库的 bot
  python3 vec_analyze.py --mode diff --competitor talkie   # 分析某竞品的全量 bot
  python3 vec_analyze.py --mode cluster                    # 全量聚类，发现所有垂类
"""
import json, os, sys, argparse
from datetime import datetime, timezone
from collections import defaultdict
import chromadb
from sentence_transformers import SentenceTransformer

DATA_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
VECDB_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
INBOX_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
COLLECTION = 'bots'
MODEL_NAME = 'paraphrase-multilingual-MiniLM-L12-v2'

# 相似度阈值（基于跨平台实测校准）
THR_SAME  = 0.80   # >0.80 → 同类
THR_NEAR  = 0.65   # 0.65~0.80 → 同大类
# <0.65 → 疑似新垂类
THR_INFO  = 15     # bot 文本长度低于此值，标记为"信息不足"

COMP_COLORS = {
    'polybuzz': '#7673ff',
    'emochi':   '#ff6b9d',
    'joyland':  '#00d4aa',
    'talkie':   '#ff9f43',
}

def parse_count(v):
    if not v: return 0
    s = str(v).lower().strip().replace(',', '')
    try:
        if s.endswith('m'): return int(float(s[:-1]) * 1_000_000)
        if s.endswith('k'): return int(float(s[:-1]) * 1_000)
        return int(float(s))
    except: return 0

def bot_to_text(bot):
    parts = [
        bot.get('name', ''),
        bot.get('subtitle', '') or bot.get('description', '') or bot.get('greeting', ''),
        ' '.join(t if isinstance(t, str) else t.get('name', '') for t in bot.get('tags', []))
    ]
    return ' | '.join(p for p in parts if p).strip()

def fmt_count(n):
    if n >= 1_000_000: return f'{n/1_000_000:.1f}M'
    if n >= 1_000: return f'{n/1_000:.0f}K'
    return str(n)

def load_inbox():
    if os.path.exists(INBOX_PATH):
        with open(INBOX_PATH) as f:
            return json.load(f)
    return []

def save_inbox(messages):
    with open(INBOX_PATH, 'w') as f:
        json.dump(messages, f, ensure_ascii=False, indent=2)

def analyze_diff(collection, model, bots, filter_fn, label):
    """对筛选出的 bot 做相似度分析，返回报告数据"""
    targets = [b for b in bots if filter_fn(b)]
    if not targets:
        print(f'无符合条件的 bot（{label}）', flush=True)
        return None

    print(f'分析目标: {len(targets)} bots ({label})', flush=True)

    texts = [bot_to_text(b) for b in targets]
    embeddings = model.encode(texts, show_progress_bar=True, batch_size=64)

    same_class   = []   # 相似度 > THR_SAME
    near_class   = []   # THR_NEAR ~ THR_SAME
    new_class    = []   # < THR_NEAR
    low_info     = []   # 信息不足，无法判断

    # 各平台同垂类分布统计
    cluster_comp = defaultdict(lambda: defaultdict(int))  # cluster_name → comp → count
    cluster_chat = defaultdict(lambda: defaultdict(int))  # cluster_name → comp → total_chat

    for bot, emb in zip(targets, embeddings):
        results = collection.query(
            query_embeddings=[emb.tolist()],
            n_results=6,
            include=['metadatas', 'distances', 'documents']
        )
        hits = list(zip(
            results['ids'][0],
            results['distances'][0],
            results['metadatas'][0],
            results['documents'][0]
        ))
        # 距离是 cosine distance（0=完全相同），转成相似度
        hits_sim = [(bid, 1 - dist, meta, doc) for bid, dist, meta, doc in hits]
        # 排除自身
        hits_sim = [(bid, sim, meta, doc) for bid, sim, meta, doc in hits_sim
                    if bid != str(bot.get('id'))]

        top = hits_sim[0] if hits_sim else None
        top_sim = top[1] if top else 0
        top_meta = top[2] if top else {}
        top_name = top_meta.get('name', '—')

        text = bot_to_text(bot)
        entry = {
            'id':         bot.get('id'),
            'name':       bot.get('name', ''),
            'competitor': bot.get('competitor', ''),
            'tags':       [t if isinstance(t, str) else t.get('name','') for t in bot.get('tags', [])],
            'chatCount':  parse_count(bot.get('chatCount', 0)),
            'top_match':  top_name,
            'top_comp':   top_meta.get('competitor', ''),
            'top_sim':    round(top_sim, 3),
            'top_tags':   top_meta.get('tags', ''),
            'text':       text,
        }

        # 信息不足，跳过相似度判断
        if len(text) < THR_INFO:
            entry['cluster'] = '信息不足'
            low_info.append(entry)
            continue

        if top_sim >= THR_SAME:
            # 找近似垂类名（用 top_tags 第一个 tag 作为 cluster 代表）
            cluster = (top_meta.get('tags', '') or '').split(',')[0].strip() or top_name
            entry['cluster'] = cluster
            same_class.append(entry)
            cluster_comp[cluster][bot.get('competitor', 'unknown')] += 1
            cluster_chat[cluster][bot.get('competitor', 'unknown')] += entry['chatCount']
        elif top_sim >= THR_NEAR:
            cluster = (top_meta.get('tags', '') or '').split(',')[0].strip() or top_name
            entry['cluster'] = cluster
            near_class.append(entry)
        else:
            entry['cluster'] = '疑似新垂类'
            new_class.append(entry)

    return {
        'label':        label,
        'total':        len(targets),
        'same_class':   same_class,
        'near_class':   near_class,
        'new_class':    new_class,
        'low_info':     low_info,
        'cluster_comp': {k: dict(v) for k, v in cluster_comp.items()},
        'cluster_chat': {k: dict(v) for k, v in cluster_chat.items()},
    }

def build_report_html(result):
    """把分析结果转成站内信 HTML"""
    label = result['label']
    total = result['total']
    same  = result['same_class']
    near  = result['near_class']
    new   = result['new_class']
    cc    = result['cluster_comp']

    # 归入已有垂类 Top10
    from collections import Counter
    cluster_counts = Counter(b['cluster'] for b in same)
    top_clusters = cluster_counts.most_common(10)

    cluster_rows = ''
    for cluster, cnt in top_clusters:
        comp_dist = cc.get(cluster, {})
        comp_str = ' / '.join(
            '<span style="color:{}">{} {}</span>'.format(COMP_COLORS.get(c, '#888'), c, n)
            for c, n in sorted(comp_dist.items(), key=lambda x: -x[1])
        )
        cluster_rows += f'<tr><td>{cluster}</td><td style="color:#7673ff;font-weight:600">{cnt}</td><td>{comp_str or "—"}</td></tr>'

    # 疑似新垂类列表
    new_rows = ''
    for b in new[:15]:
        tags = ', '.join(b['tags'][:3]) if b['tags'] else '无 tag'
        sim_color = '#ff6b9d' if b['top_sim'] < 0.5 else '#ffaa44'
        new_rows += f'<tr><td>{b["name"]}</td><td style="color:#aaa">{b["competitor"]}</td><td>{tags}</td><td style="color:{sim_color}">{b["top_sim"]}</td></tr>'

    low  = result['low_info']
    html = f'''<h3>📋 分析范围</h3>
<p>本次分析对象：<strong style="color:#7673ff">{label}</strong>，共 <strong>{total}</strong> 个 bot</p>
<p>相似度阈值：同类 &gt; {THR_SAME} &nbsp;|&nbsp; 同大类 {THR_NEAR}~{THR_SAME} &nbsp;|&nbsp; 新垂类 &lt; {THR_NEAR}</p>

<h3>📊 分类结果</h3>
<table>
  <tr><th>分类</th><th>数量</th><th>占比</th></tr>
  <tr><td>✅ 归入已有垂类（高度相似）</td><td class="hl">{len(same)}</td><td>{len(same)/total*100:.1f}%</td></tr>
  <tr><td>🔶 同大类（中度相似）</td><td class="hl">{len(near)}</td><td>{len(near)/total*100:.1f}%</td></tr>
  <tr><td>🆕 疑似新垂类（低相似）</td><td class="hl">{len(new)}</td><td>{len(new)/total*100:.1f}%</td></tr>
  <tr><td>⚠️ 信息不足（名称过短，无 tag）</td><td style="color:#555">{len(low)}</td><td>{len(low)/total*100:.1f}%</td></tr>
</table>

<h3>🏷️ 主要垂类分布（Top 10）</h3>
<table>
  <tr><th>垂类</th><th>新增数</th><th>各平台分布</th></tr>
  {cluster_rows or "<tr><td colspan='3' style='color:#555'>无数据</td></tr>"}
</table>

<h3>🆕 疑似新垂类 Bot（相似度 &lt; {THR_NEAR}）</h3>
<table>
  <tr><th>名称</th><th>平台</th><th>Tags</th><th>最高相似度</th></tr>
  {new_rows or "<tr><td colspan='4' style='color:#555'>无新垂类</td></tr>"}
</table>
{"<p style='color:#555;font-size:11px'>（仅展示前15条）</p>" if len(new) > 15 else ""}

<h3>💡 小结</h3>
<p>{'新入库 bot 中疑似新垂类占比较高，建议重点关注。' if len(new)/max(total,1) > 0.2 else '新入库 bot 整体与现有垂类高度重合，无明显新方向。'}
{'存在 ' + str(len(new)) + ' 个低相似度 bot，可能是新赛道信号。' if new else ''}
</p>'''
    return html

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['diff', 'cluster'], default='diff')
    parser.add_argument('--since', default='', help='按 indexedAt 过滤，如 2026-03-19')
    parser.add_argument('--competitor', default='', help='按竞品名过滤，如 talkie')
    parser.add_argument('--output', default='print', choices=['print', 'inbox'])
    args = parser.parse_args()

    print('[1/3] 加载数据 + 向量库...', flush=True)
    with open(DATA_PATH) as f:
        bots = json.load(f)

    client = chromadb.PersistentClient(path=VECDB_PATH)
    collection = client.get_or_create_collection(COLLECTION, metadata={'hnsw:space': 'cosine'})
    print(f'     库中 {collection.count()} 条向量', flush=True)

    print('[2/3] 加载 Embedding 模型...', flush=True)
    model = SentenceTransformer(MODEL_NAME)

    print('[3/3] 开始分析...', flush=True)
    if args.mode == 'diff':
        # 构建过滤函数
        filters = []
        if args.since:
            filters.append(lambda b: (b.get('indexedAt') or '') >= args.since)
        if args.competitor:
            filters.append(lambda b: b.get('competitor') == args.competitor)
        if not filters:
            print('diff 模式需要 --since 或 --competitor 参数', flush=True)
            sys.exit(1)
        filter_fn = lambda b: all(f(b) for f in filters)
        label_parts = []
        if args.since: label_parts.append(f'{args.since} 之后新入库')
        if args.competitor: label_parts.append(f'竞品={args.competitor}')
        label = ' & '.join(label_parts)

        result = analyze_diff(collection, model, bots, filter_fn, label)
        if not result:
            sys.exit(0)

        if args.output == 'inbox':
            html = build_report_html(result)
            inbox = load_inbox()

            now = datetime.now().strftime('%Y-%m-%d %H:%M')
            msg = {
                'id':      len(inbox) + 1,
                'subject': f'🤖 垂类分析报告 — {label}（{now}）',
                'preview': f'共分析 {result["total"]} 个 bot，疑似新垂类 {len(result["new_class"])} 个',
                'time':    now,
                'unread':  True,
                'body':    html,
                'meta':    {
                    'total':     result['total'],
                    'same':      len(result['same_class']),
                    'near':      len(result['near_class']),
                    'new':       len(result['new_class']),
                }
            }
            inbox.insert(0, msg)
            save_inbox(inbox)
            print(f'✅ 报告已写入站内信（id={msg["id"]}）', flush=True)
        else:
            # 打印摘要
            r = result
            print(f'\n=== 分析结果 ===')
            print(f'总计: {r["total"]} | 同类: {len(r["same_class"])} | 同大类: {len(r["near_class"])} | 新垂类: {len(r["new_class"])} | 信息不足: {len(r["low_info"])}')
            if r['same_class']:
                from collections import Counter
                clusters = Counter(b['cluster'] for b in r['same_class'])
                print('\n已有垂类 Top10:')
                for c, n in clusters.most_common(10):
                    print(f'  {c}: {n}')
            if r['new_class']:
                print('\n疑似新垂类:')
                for b in r['new_class'][:10]:
                    print(f'  [{b["competitor"]}] {b["name"]} | 相似度: {b["top_sim"]} | 最近: {b["top_match"]} | tags: {",".join(b["tags"][:3])}')

if __name__ == '__main__':
    main()
