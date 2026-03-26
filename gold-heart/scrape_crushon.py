"""
CrushOn AI Bot Card Scraper

Scrapes bot cards from crushon.ai using its tRPC API.
Uses curl_cffi to bypass Cloudflare protection.
Supports tag filtering, cursor-based pagination, and sorting.

Note: greeting is not available from the list API (requires individual
character detail pages behind additional CF challenges).

Usage:
  python scrape_crushon.py                          # Top bots (recent-hits)
  python scrape_crushon.py --all-tags               # Scrape all 106 tags
  python scrape_crushon.py --tag anime              # Single tag (slug)
  python scrape_crushon.py --tag anime --pages 5    # 5 pages of 30 bots
  python scrape_crushon.py --all-tags -o data/      # Save per-tag JSONs
  python scrape_crushon.py --list-tags              # Show all tags
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.parse

from curl_cffi import requests as cffi_requests

BASE_URL = "https://crushon.ai"
TRPC_BASE = f"{BASE_URL}/api/trpc"
PER_PAGE = 30

TAG_LIST = [
    # SFW tags
    "action", "alien", "angel", "animal", "anime", "anthro",
    "any-pov", "assistant", "books", "caring", "cartoon",
    "chat-memories", "comedy", "cute", "demon", "detective",
    "editor-choice", "elf", "enemies-to-lovers", "fairytale",
    "fantasy", "female-pov", "feral", "fictional", "fluff",
    "friend", "game", "genderless", "giant", "gothic",
    "group-chat", "hero", "historical", "image", "magical",
    "male-pov", "monster", "monster-girl", "movie", "multiple",
    "muscle", "mythology", "non-english", "non-human", "oc",
    "pokemon", "robot", "royalty", "rpg", "sci-fi", "story",
    "vampire", "virtual-human", "vtuber", "wholesome",
    # NSFW tags
    "bdsm", "bisexual", "bondage", "bully", "cheating",
    "cnc", "corruption", "crossdressing", "dead-dove", "dilf",
    "dominant", "expansion", "femboy", "femdom", "fetish",
    "furry", "futanari", "gay", "hetero", "horror",
    "impregnation", "kinky", "kuudere", "lactation", "lesbian",
    "mafia", "milf", "ntr", "omegaverse", "philosophy",
    "politics", "religion", "seductive", "size-difference",
    "smut", "step-family", "straight", "submissive", "tomboy",
    "trans-female", "trans-male", "tsundere", "vanilla",
    "villain", "vore", "yandere",
]


def _make_session() -> cffi_requests.Session:
    return cffi_requests.Session(impersonate="chrome")


def _trpc_get(session: cffi_requests.Session, procedure: str, input_data: dict) -> dict:
    encoded = urllib.parse.quote(json.dumps(input_data))
    url = f"{TRPC_BASE}/{procedure}?batch=1&input={encoded}"
    resp = session.get(url, headers={"Referer": f"{BASE_URL}/"}, timeout=20)
    resp.raise_for_status()
    return resp.json()


def get_tags(session: cffi_requests.Session | None = None) -> list[dict]:
    """Fetch all character tags from the API."""
    sess = session or _make_session()
    data = _trpc_get(sess, "character.getTags", {
        "0": {"json": None, "meta": {"values": ["undefined"]}}
    })
    result = data[0]["result"]["data"]["json"]
    if isinstance(result, list) and result and isinstance(result[0], dict) and "slug" in result[0]:
        return result
    return []


def _fetch_page(
    session: cffi_requests.Session,
    tag: str | None = None,
    cursor: int | None = None,
    count: int = PER_PAGE,
    sort_tag: str = "recent-hits",
) -> dict:
    params = {
        "tags": [tag] if tag else [],
        "collectionKind": "",
        "sortTag": sort_tag,
        "nsfw": False,
        "gender": 0,
        "count": count,
        "locale": "en",
        "flyingNsfw": False,
        "version": 5864093,
        "direction": "forward",
    }
    if cursor is not None:
        params["cursor"] = cursor

    data = _trpc_get(session, "character.getCharactersByTag", {"0": {"json": params}})
    return data[0]["result"]["data"]["json"]


def _normalize_bot(c: dict, greeting: str = "") -> dict:
    metric = c.get("metric") or {}
    tags = c.get("tags") or []
    tag_labels = [
        t.get("label", t.get("slug", ""))
        for t in tags if isinstance(t, dict)
    ]
    user = c.get("user") or {}

    return {
        "id": c.get("id", ""),
        "name": c.get("name", ""),
        "brief": c.get("description", ""),
        "greeting": greeting,
        "tags": tag_labels,
        "total_chat_count": metric.get("message_count", 0),
        "avatar_url": c.get("avatar", ""),
        "creator": c.get("creator", ""),
        "creator_id": user.get("id", ""),
        "chat_url": f"{BASE_URL}/character/{c['id']}" if c.get("id") else "",
        "likes": c.get("likes", 0),
        "gender": c.get("gender", 0),
        "rating": c.get("rating", 0),
    }


def _fetch_greeting(session: cffi_requests.Session, char_id: str) -> str:
    """Fetch greeting from character detail API."""
    try:
        data = _trpc_get(session, "character.getCharacter", {
            "0": {"json": {"characterId": char_id, "version": 0, "displayPosition": 0}}
        })
        result = data[0]["result"]["data"]["json"]
        return result.get("greeting", "") or ""
    except Exception:
        return ""


def enrich_greetings(
    bots: list[dict],
    session: cffi_requests.Session | None = None,
    delay: float = 0.3,
) -> list[dict]:
    """Fill in greeting for each bot via the detail API."""
    sess = session or _make_session()
    for i, bot in enumerate(bots):
        if bot.get("greeting"):
            continue
        bot["greeting"] = _fetch_greeting(sess, bot["id"])
        if delay > 0 and i < len(bots) - 1:
            time.sleep(delay)
    return bots


def scrape_tag(
    tag: str | None = None,
    pages: int = 1,
    session: cffi_requests.Session | None = None,
    sort_tag: str = "recent-hits",
    no_greeting: bool = False,
    greeting_delay: float = 0.3,
) -> list[dict]:
    """Fetch bots for a tag with cursor-based pagination + greeting enrichment."""
    sess = session or _make_session()
    seen: dict[str, dict] = {}
    cursor = None

    for p in range(pages):
        try:
            result = _fetch_page(sess, tag=tag, cursor=cursor, sort_tag=sort_tag)
        except Exception as e:
            print(f"  [!] API error (page {p + 1}): {e}", file=sys.stderr)
            break

        chars = result.get("characters", [])
        if not chars:
            break

        for c in chars:
            bot = _normalize_bot(c)
            if bot["id"] and bot["id"] not in seen:
                seen[bot["id"]] = bot

        cursor = result.get("nextCursor")
        if cursor is None:
            break

        if p < pages - 1:
            time.sleep(0.5)

    bots = list(seen.values())
    if not no_greeting and bots:
        enrich_greetings(bots, session=sess, delay=greeting_delay)
    return bots


def scrape_all_tags(
    output_dir: str = "crushon_tags",
    pages_per_tag: int = 1,
    tag_delay: float = 1.0,
    sort_tag: str = "recent-hits",
    no_greeting: bool = False,
    greeting_delay: float = 0.3,
) -> dict[str, list[dict]]:
    """Scrape bots for every tag. Returns {tag_slug: [bots]}."""
    os.makedirs(output_dir, exist_ok=True)
    session = _make_session()
    all_results: dict[str, list[dict]] = {}
    total = len(TAG_LIST)

    for idx, tag in enumerate(TAG_LIST, 1):
        print(f"\n{'=' * 60}")
        print(f"[{idx}/{total}] Tag: {tag}")
        print(f"{'=' * 60}")

        bots = scrape_tag(
            tag=tag, pages=pages_per_tag, session=session,
            sort_tag=sort_tag, no_greeting=no_greeting,
            greeting_delay=greeting_delay,
        )
        all_results[tag] = bots

        safe = re.sub(r"[^a-zA-Z0-9]+", "_", tag).strip("_").lower()
        path = os.path.join(output_dir, f"{safe}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        g = sum(1 for b in bots if b.get("greeting"))
        print(f"[+] {len(bots)} bots ({g} with greeting) → {path}")

        if idx < total and tag_delay > 0:
            time.sleep(tag_delay)

    unique = {b["id"] for bots in all_results.values() for b in bots}
    print(f"\n{'=' * 60}")
    print(f"Done! {total} tags, {len(unique)} unique bots total")
    for tag, bots in all_results.items():
        print(f"  {tag}: {len(bots)}")
    print(f"{'=' * 60}")

    return all_results


def _print_summary(bots: list[dict]):
    print(f"\n{'=' * 60}")
    print(f"Total: {len(bots)} bots")
    print(f"{'=' * 60}")
    for i, b in enumerate(bots[:10], 1):
        print(f"\n--- Bot {i} ---")
        print(f"  Name:    {b.get('name', 'N/A')}")
        print(f"  ID:      {b.get('id', 'N/A')[:20]}")
        brief = b.get("brief", "")
        if brief:
            print(f"  Brief:   {brief[:80]}{'...' if len(brief) > 80 else ''}")
        greeting = b.get("greeting", "")
        if greeting:
            print(f"  Greeting:{greeting[:100]}{'...' if len(greeting) > 100 else ''}")
        tags = b.get("tags", [])
        if tags:
            print(f"  Tags:    {', '.join(tags[:5])}")
        cnt = b.get("total_chat_count", 0)
        if cnt:
            print(f"  Chats:   {cnt:,}")
        url = b.get("chat_url", "")
        if url:
            print(f"  URL:     {url}")
    if len(bots) > 10:
        print(f"\n  ... and {len(bots) - 10} more bots")
    print()


def main():
    parser = argparse.ArgumentParser(description="Scrape CrushOn AI bot cards")
    parser.add_argument("--all-tags", action="store_true",
                        help="Scrape all tags")
    parser.add_argument("--tag", type=str, default=None,
                        help="Tag slug to scrape (e.g. anime, romance)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output path — directory for --all-tags, file for single")
    parser.add_argument("--pages", type=int, default=1,
                        help="Pages per tag (30 bots/page, default=1)")
    parser.add_argument("--tag-delay", type=float, default=1.0,
                        help="Delay between tags in seconds (default=1)")
    parser.add_argument("--list-tags", action="store_true",
                        help="List all available tags from the API")
    parser.add_argument("--sort", type=str, default="recent-hits",
                        help="Sort mode (default=recent-hits)")
    parser.add_argument("--no-greeting", action="store_true",
                        help="Skip fetching greetings (faster)")
    parser.add_argument("--greeting-delay", type=float, default=0.3,
                        help="Delay between greeting requests (default=0.3)")
    args = parser.parse_args()

    if args.list_tags:
        tags = get_tags()
        for t in tags:
            nsfw = " [NSFW]" if t.get("nsfw") else ""
            print(f"  {t['slug']:25s} {t['label']}{nsfw}")
        print(f"\n  Total: {len(tags)} tags")
        return

    if args.all_tags:
        scrape_all_tags(
            output_dir=args.output or "crushon_tags",
            pages_per_tag=args.pages,
            tag_delay=args.tag_delay,
            sort_tag=args.sort,
            no_greeting=args.no_greeting,
            greeting_delay=args.greeting_delay,
        )
        return

    tag = args.tag
    label = tag or "all (no filter)"
    print(f"[*] Scraping '{label}' ({args.pages} page(s), {PER_PAGE}/page) ...")
    bots = scrape_tag(
        tag=tag, pages=args.pages, sort_tag=args.sort,
        no_greeting=args.no_greeting, greeting_delay=args.greeting_delay,
    )
    print(f"[+] Got {len(bots)} bots")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved to {args.output}")
    else:
        _print_summary(bots)


if __name__ == "__main__":
    main()
