"""
谛听 Greeting Enricher - 使用 scrape_polybuzz.py 的核心 fetch_greeting 逻辑
"""
import json
import time
import sys
import os

sys.path.insert(0, '/Users/cuishijie/delete/golden-heart')
from scrape_polybuzz import fetch_greeting, _make_session

DATA_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
PROGRESS_PATH = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/crawl_progress.json'

def main():
    with open(DATA_PATH, 'r') as f:
        bots = json.load(f)

    session = _make_session()
    to_fetch = [(i, b) for i, b in enumerate(bots) if b.get('url') and not b.get('greeting')]
    total = len(to_fetch)
    print(f"[*] 待解析: {total}", flush=True)

    done = 0
    for idx, bot in to_fetch:
        url = bot.get('url', '')
        if not url:
            continue
        info = fetch_greeting(url, session=session)
        if info.get('greeting'):
            bots[idx]['greeting'] = info['greeting']
        if info.get('creator') and not bots[idx].get('creator'):
            bots[idx]['creator'] = info['creator']
        done += 1

        if done % 5 == 0 or done == total:
            with open(DATA_PATH + '.tmp', 'w') as f:
                json.dump(bots, f, indent=2, ensure_ascii=False)
            os.replace(DATA_PATH + '.tmp', DATA_PATH)
            g_count = sum(1 for b in bots if b.get('greeting'))
            with open(PROGRESS_PATH, 'w') as f:
                json.dump({
                    "currentTask": f"解析: {bot.get('name','')}",
                    "completedCategories": done,
                    "totalCategories": total,
                    "totalBots": len(bots),
                    "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                }, f)
            print(f"[+] {done}/{total} (greetings: {g_count})", flush=True)
        time.sleep(1.5)

    with open(DATA_PATH, 'w') as f:
        json.dump(bots, f, indent=2, ensure_ascii=False)
    g_count = sum(1 for b in bots if b.get('greeting'))
    print(f"[done] final: {g_count} greetings", flush=True)

if __name__ == "__main__":
    main()
