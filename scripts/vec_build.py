#!/usr/bin/env python3
"""
vec_build.py — 全量建立 Bot 向量库
从 full_discovery.json 读取所有 bot，向量化后写入 ChromaDB
用法: python3 vec_build.py [--rebuild]
"""
import json, os, sys, argparse
import chromadb
from sentence_transformers import SentenceTransformer

DATA_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
VECDB_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/vector_db'
COLLECTION  = 'bots'
MODEL_NAME  = 'paraphrase-multilingual-MiniLM-L12-v2'
BATCH_SIZE  = 128

def parse_count(v):
    """把 '12.5m' / '300k' / 12345 / None 统一转成 int"""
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
    parser.add_argument('--rebuild', action='store_true', help='删除旧库重建')
    args = parser.parse_args()

    print(f'[1/4] 读取 bot 数据...', flush=True)
    with open(DATA_PATH) as f:
        bots = json.load(f)
    print(f'     共 {len(bots)} bots', flush=True)

    print(f'[2/4] 初始化 ChromaDB ({VECDB_PATH})...', flush=True)
    client = chromadb.PersistentClient(path=VECDB_PATH)

    if args.rebuild:
        try:
            client.delete_collection(COLLECTION)
            print('     旧库已删除', flush=True)
        except:
            pass

    collection = client.get_or_create_collection(
        name=COLLECTION,
        metadata={'hnsw:space': 'cosine'}
    )

    # 已存在的 id，增量跳过
    existing = set()
    try:
        existing = set(collection.get()['ids'])
        print(f'     库中已有 {len(existing)} 条', flush=True)
    except:
        pass

    print(f'[3/4] 加载 Embedding 模型...', flush=True)
    model = SentenceTransformer(MODEL_NAME)

    # 过滤掉已入库的
    to_add = [b for b in bots if b.get('id') and str(b['id']) not in existing]
    print(f'     待向量化: {len(to_add)} bots', flush=True)

    if not to_add:
        print('     无新增，已是最新，退出', flush=True)
        sys.exit(0)

    print(f'[4/4] 批量向量化 + 写入 (batch={BATCH_SIZE})...', flush=True)
    total = 0
    for i in range(0, len(to_add), BATCH_SIZE):
        batch = to_add[i:i+BATCH_SIZE]
        texts = [bot_to_text(b) for b in batch]
        ids   = [str(b['id']) for b in batch]
        metas = [{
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
        print(f'     {total}/{len(to_add)} done', flush=True)

    print(f'\n✅ 完成！库中总计 {collection.count()} 条向量', flush=True)

if __name__ == '__main__':
    main()
