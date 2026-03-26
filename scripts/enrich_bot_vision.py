#!/usr/bin/env python3
"""
enrich_bot_vision.py — 用视觉模型补全 bot 的 tags/description，并拦截无关图片

逻辑：
1. 扫描 full_discovery.json，找出缺 tags 或 description 的 bot
2. 用 bot 的 avatar 图片调用视觉模型（gemini-2.0-flash）
3. 判断是否与「AI角色聊天」相关：
   - 相关：补全 tags + description，写回数据库
   - 无关：打上 _filtered=true 标记（不删，留审计）
4. 异步触发向量库增量更新

用法:
  python3 enrich_bot_vision.py [--limit 100] [--competitor talkie] [--dry-run]
"""

import json, os, sys, time, argparse, re, subprocess
from urllib import request, error

DATA_PATH  = '/Users/cuishijie/.openclaw/workspace/diting/resources/polybuzz/full_discovery.json'
ENV_PATH   = '/Users/cuishijie/.openclaw/workspace/diting/.env.vision'
LOG_PATH   = '/tmp/enrich_bot_vision.log'
VENV_PY    = '/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3'
VEC_UPDATE = '/Users/cuishijie/.openclaw/workspace/diting/scripts/vec_update.py'

MODEL      = 'google/gemini-2.0-flash-001'
MAX_TOKENS = 300
DELAY      = 0.5   # 每张图间隔秒数（避免限流）

PROMPT = """You are analyzing an AI character avatar image for a roleplay chat app.

Answer ONLY with valid JSON (no markdown, no explanation):
{
  "is_ai_character": true or false,
  "reason": "brief reason if false",
  "character_type": "anime / realistic / fantasy / sci-fi / chibi / other",
  "gender": "male / female / unknown / non-human",
  "personality_tags": ["3-5 personality or archetype tags, e.g. tsundere, villain, shy, warrior"],
  "content_tags": ["2-3 setting/genre tags, e.g. romance, horror, adventure"],
  "description": "One concise sentence describing this character's personality and archetype"
}

is_ai_character = false if the image shows: real-world objects, screenshots, logos, ads, food, animals without character persona, random photos, or anything unrelated to a fictional character for chat."""


def load_key():
    if os.path.exists(ENV_PATH):
        with open(ENV_PATH) as f:
            for line in f:
                if line.startswith('OPENROUTER_API_KEY='):
                    return line.strip().split('=', 1)[1]
    return os.environ.get('OPENROUTER_API_KEY', '')


def call_vision(avatar_url, api_key):
    payload = json.dumps({
        'model': MODEL,
        'max_tokens': MAX_TOKENS,
        'messages': [{
            'role': 'user',
            'content': [
                {'type': 'text', 'text': PROMPT},
                {'type': 'image_url', 'image_url': {'url': avatar_url}}
            ]
        }]
    }).encode()

    req = request.Request(
        'https://openrouter.ai/api/v1/chat/completions',
        data=payload,
        method='POST',
        headers={
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json',
            'HTTP-Referer': 'https://diting.local',
        }
    )
    with request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read())


def parse_response(text):
    """从模型返回里提取 JSON"""
    # 去掉 markdown 代码块
    text = re.sub(r'```json?\s*', '', text).replace('```', '').strip()
    try:
        return json.loads(text)
    except:
        # 尝试提取第一个 {...}
        m = re.search(r'\{.*\}', text, re.DOTALL)
        if m:
            try: return json.loads(m.group())
            except: pass
    return None


def log(msg):
    print(msg, flush=True)
    with open(LOG_PATH, 'a') as f:
        f.write(msg + '\n')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=0, help='最多处理多少个 bot，0=全部')
    parser.add_argument('--competitor', default='', help='只处理指定竞品')
    parser.add_argument('--dry-run', action='store_true', help='只打印不写入')
    parser.add_argument('--force', action='store_true', help='强制重新处理已有描述的 bot')
    args = parser.parse_args()

    api_key = load_key()
    if not api_key:
        print('❌ 未找到 OPENROUTER_API_KEY，请检查 .env.vision', flush=True)
        sys.exit(1)

    with open(DATA_PATH) as f:
        bots = json.load(f)

    # 筛选需要处理的 bot
    targets = []
    for b in bots:
        if not b.get('avatar'): continue
        if args.competitor and b.get('competitor') != args.competitor: continue
        if b.get('_filtered'): continue  # 已拦截的跳过
        # 缺 tags 或 description，或 force 模式
        needs = (
            not b.get('tags') or len(b.get('tags', [])) == 0 or
            not b.get('subtitle') or len(b.get('subtitle', '').strip()) < 5
        )
        if needs or args.force:
            targets.append(b)

    if args.limit > 0:
        targets = targets[:args.limit]

    log(f'[enrich_bot_vision] 待处理: {len(targets)} bots | model={MODEL} | dry_run={args.dry_run}')

    enriched = filtered = errors = 0
    bot_map = {b['id']: b for b in bots}

    for i, bot in enumerate(targets):
        avatar = bot.get('avatar', '')
        name   = bot.get('name', '')
        comp   = bot.get('competitor', '')

        log(f'[{i+1}/{len(targets)}] {comp} / {name}')

        try:
            resp = call_vision(avatar, api_key)
            content = resp.get('choices', [{}])[0].get('message', {}).get('content', '')
            parsed = parse_response(content)

            if not parsed:
                log(f'  ⚠️  解析失败: {content[:100]}')
                errors += 1
                continue

            is_char = parsed.get('is_ai_character', True)

            if not is_char:
                reason = parsed.get('reason', '')
                log(f'  🚫 拦截 [{reason}]')
                if not args.dry_run:
                    bot_map[bot['id']]['_filtered'] = True
                    bot_map[bot['id']]['_filter_reason'] = reason
                filtered += 1
            else:
                tags = list(set(
                    parsed.get('personality_tags', []) +
                    parsed.get('content_tags', []) +
                    ([parsed.get('character_type')] if parsed.get('character_type') else []) +
                    ([parsed.get('gender')] if parsed.get('gender') not in ('unknown', None) else [])
                ))
                desc = parsed.get('description', '')
                log(f'  ✅ tags={tags[:4]} | {desc[:60]}')
                if not args.dry_run:
                    existing = bot_map[bot['id']]
                    if not existing.get('tags') or len(existing.get('tags', [])) == 0:
                        existing['tags'] = tags
                    if not existing.get('subtitle') or len(existing.get('subtitle','').strip()) < 5:
                        existing['subtitle'] = desc
                    existing['_enriched'] = True
                enriched += 1

        except error.HTTPError as e:
            body = e.read().decode()[:100]
            log(f'  ❌ HTTP {e.code}: {body}')
            errors += 1
            if e.code == 429:
                log('  限流，等待 10s...')
                time.sleep(10)
        except Exception as e:
            log(f'  ❌ {e}')
            errors += 1

        time.sleep(DELAY)

    # 写回
    if not args.dry_run and (enriched + filtered) > 0:
        updated_bots = list(bot_map.values())
        with open(DATA_PATH, 'w') as f:
            json.dump(updated_bots, f, ensure_ascii=False, indent=2)
        log(f'\n💾 已写入数据库')

        # 触发向量增量更新
        today = time.strftime('%Y-%m-%d')
        subprocess.Popen(
            [VENV_PY, VEC_UPDATE, '--since', today],
            stdout=open(LOG_PATH, 'a'), stderr=subprocess.STDOUT
        )
        log(f'🔄 已触发向量更新')

    log(f'\n=== 完成 ===')
    log(f'✅ 补全: {enriched} | 🚫 拦截: {filtered} | ❌ 错误: {errors}')


if __name__ == '__main__':
    main()
