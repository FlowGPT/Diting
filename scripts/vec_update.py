#!/usr/bin/env python3
"""
vec_update.py — 增量更新向量库 + 触发垂类分析
爬虫 job 完成后调用，只处理新入库的 bot

用法:
  python3 vec_update.py --since 2026-03-19T10:00   # 处理该时间之后入库的 bot
  python3 vec_update.py --since 2026-03-19T10:00 --analyze   # 更新后同时做分析
"""
import json, os, sys, argparse, subprocess
from datetime import datetime

DATA_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
VECDB_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
INBOX_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/inbox.json'
COLLECTION = 'bots'
MODEL_NAME = 'paraphrase-multilingual-MiniLM-L12-v2'
BATCH_SIZE = 64
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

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

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--since', required=True, help='ISO 时间前缀，如 2026-03-19 或 2026-03-19T10:00')
    parser.add_argument('--analyze', action='store_true', help='更新完成后自动触发垂类分析并推站内信')
    args = parser.parse_args()

    print(f'[vec_update] since={args.since}', flush=True)

    print('[1/3] 读取 bot 数据...', flush=True)
    with open(DATA_PATH) as f:
        bots = json.load(f)

    # 筛选新 bot
    new_bots = [b for b in bots if (b.get('indexedAt') or '') >= args.since and b.get('id')]
    print(f'     新入库 bot: {len(new_bots)} 个（since {args.since}）', flush=True)

    if not new_bots:
        print('     无新增，跳过向量更新', flush=True)
        if args.analyze:
            print('[vec_update] 无新 bot，跳过分析', flush=True)
        return

    print('[2/3] 初始化向量库...', flush=True)
    import chromadb
    from sentence_transformers import SentenceTransformer

    client = chromadb.PersistentClient(path=VECDB_PATH)
    collection = client.get_or_create_collection(COLLECTION, metadata={'hnsw:space': 'cosine'})

    # 过滤已存在的
    existing = set(collection.get(ids=[str(b['id']) for b in new_bots])['ids'])
    to_add = [b for b in new_bots if str(b['id']) not in existing]
    print(f'     待写入: {len(to_add)} 个（跳过已存在 {len(existing)} 个）', flush=True)

    if not to_add:
        print('     全部已存在，跳过写入', flush=True)
    else:
        print('[3/3] 向量化 + 写入...', flush=True)
        model = SentenceTransformer(MODEL_NAME)
        total = 0
        for i in range(0, len(to_add), BATCH_SIZE):
            batch = to_add[i:i+BATCH_SIZE]
            texts      = [bot_to_text(b) for b in batch]
            ids        = [str(b['id']) for b in batch]
            metas      = [{
                'name':       b.get('name', ''),
                'competitor': b.get('competitor', 'unknown'),
                'tags':       ','.join(t if isinstance(t, str) else t.get('name','') for t in b.get('tags', [])),
                'chatCount':  parse_count(b.get('chatCount', 0)),
                'indexedAt':  b.get('indexedAt', ''),
                'url':        b.get('url', ''),
            } for b in batch]
            embeddings = model.encode(texts, show_progress_bar=False).tolist()
            collection.add(ids=ids, embeddings=embeddings, metadatas=metas, documents=texts)
            total += len(batch)
            print(f'     {total}/{len(to_add)} 写入完成', flush=True)

        print(f'✅ 向量库更新完成，库中总计 {collection.count()} 条', flush=True)

    # 触发分析
    if args.analyze:
        print(f'\n[vec_update] 触发垂类分析（since={args.since}）...', flush=True)
        venv_python = os.path.join(SCRIPT_DIR, '..', '.venv', 'bin', 'python3')
        analyze_script = os.path.join(SCRIPT_DIR, 'vec_analyze.py')
        result = subprocess.run(
            [venv_python, analyze_script,
             '--mode', 'diff',
             '--since', args.since,
             '--output', 'inbox'],
            capture_output=True, text=True
        )
        print(result.stdout, end='', flush=True)
        if result.returncode != 0:
            print(f'[vec_update] 分析失败: {result.stderr[:300]}', flush=True)
        else:
            print('[vec_update] 分析报告已推送至站内信 ✅', flush=True)

if __name__ == '__main__':
    main()
