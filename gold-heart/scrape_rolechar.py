"""
Rolechar AI Bot Card Scraper

Scrapes bot cards from rolechar.com using its REST API.
Clean JSON API — no Cloudflare bypass needed.
Supports mode filtering (sfw/nsfw/all), pagination, and greeting enrichment.

The site has a small dataset (~200 characters total), so full scrapes are fast.

Usage:
  python scrape_rolechar.py                        # All SFW bots (trending)
  python scrape_rolechar.py --mode all             # SFW + NSFW
  python scrape_rolechar.py --mode nsfw            # NSFW only
  python scrape_rolechar.py --no-greeting          # Skip greeting (faster)
  python scrape_rolechar.py --list-tags            # Show all tags
  python scrape_rolechar.py -o bots.json           # Save to file
"""

import argparse
import json
import os
import sys
import time

import requests

BASE_URL = "https://rolechar.com"
API_URL = "https://api.rolechar.com"
CDN_PREFIX = "https://cdn.rolechar.com/"
PER_PAGE = 100


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
        "Referer": f"{BASE_URL}/",
    })
    return session


def get_tags(session: requests.Session | None = None) -> list[dict]:
    """Fetch all available tags."""
    sess = session or _make_session()
    resp = sess.get(f"{API_URL}/tags", timeout=15)
    resp.raise_for_status()
    return resp.json()


def _fetch_page(
    session: requests.Session,
    mode: str = "sfw",
    page: int = 1,
    per_page: int = PER_PAGE,
    sort: str = "trending",
) -> dict:
    resp = session.get(
        f"{API_URL}/characters/query",
        params={
            "mode": mode,
            "page": page,
            "perPage": per_page,
            "generalSort": sort,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def _fetch_detail(session: requests.Session, char_id: str) -> dict | None:
    """Fetch character detail including greeting."""
    try:
        resp = session.get(f"{API_URL}/characters/{char_id}", timeout=15)
        resp.raise_for_status()
        return resp.json()
    except Exception:
        return None


def _normalize_bot(c: dict, greeting: str = "") -> dict:
    tags_raw = c.get("character_tags") or []
    tag_labels = []
    for t in tags_raw:
        tag_obj = t.get("tags", t) if isinstance(t, dict) else {}
        name = tag_obj.get("join_name") or tag_obj.get("name", "")
        if name:
            tag_labels.append(name)

    stats = c.get("character_stats") or {}
    avatar = c.get("avatar", "")
    if avatar and not avatar.startswith("http"):
        avatar = CDN_PREFIX + avatar

    return {
        "id": c.get("id", ""),
        "name": c.get("name", ""),
        "brief": c.get("description", ""),
        "greeting": greeting,
        "tags": tag_labels,
        "total_chat_count": stats.get("message_count", 0),
        "chat_count": stats.get("chat_count", 0),
        "avatar_url": avatar,
        "creator": c.get("creator_name", ""),
        "creator_id": c.get("creator_id", ""),
        "chat_url": f"{BASE_URL}/characters/{c['id']}" if c.get("id") else "",
        "is_nsfw": c.get("is_nsfw", False),
        "creator_verified": c.get("creator_verified", False),
    }


def scrape_all(
    mode: str = "sfw",
    sort: str = "trending",
    session: requests.Session | None = None,
    no_greeting: bool = False,
    greeting_delay: float = 0.3,
) -> list[dict]:
    """Fetch all bots with optional greeting enrichment."""
    sess = session or _make_session()
    all_bots: list[dict] = []
    page = 1

    while True:
        result = _fetch_page(sess, mode=mode, page=page, sort=sort)
        chars = result.get("data", [])
        if not chars:
            break

        for c in chars:
            greeting = ""
            if not no_greeting:
                detail = _fetch_detail(sess, c["id"])
                if detail:
                    greeting = detail.get("first_message", "") or ""
                if greeting_delay > 0:
                    time.sleep(greeting_delay)

            bot = _normalize_bot(c, greeting=greeting)
            all_bots.append(bot)

        total = result.get("size", 0)
        if page * PER_PAGE >= total:
            break
        page += 1

    return all_bots


TAG_LIST: list[str] = []


def _init_tag_list():
    """Populate TAG_LIST from the API on first import (lazy)."""
    global TAG_LIST
    if TAG_LIST:
        return
    try:
        tags = get_tags()
        TAG_LIST.clear()
        for t in tags:
            jn = t.get("join_name") or t.get("name", "")
            if jn:
                TAG_LIST.append(jn)
    except Exception:
        pass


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
            print(f"  Msgs:    {cnt:,}")
        url = b.get("chat_url", "")
        if url:
            print(f"  URL:     {url}")
    if len(bots) > 10:
        print(f"\n  ... and {len(bots) - 10} more bots")
    print()


def main():
    parser = argparse.ArgumentParser(description="Scrape Rolechar AI bot cards")
    parser.add_argument("--mode", type=str, default="sfw",
                        choices=["sfw", "nsfw", "all"],
                        help="Content mode (default=sfw)")
    parser.add_argument("--sort", type=str, default="trending",
                        help="Sort mode (default=trending)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output file path")
    parser.add_argument("--no-greeting", action="store_true",
                        help="Skip fetching greetings (faster)")
    parser.add_argument("--greeting-delay", type=float, default=0.3,
                        help="Delay between greeting requests (default=0.3)")
    parser.add_argument("--list-tags", action="store_true",
                        help="List all available tags")
    args = parser.parse_args()

    if args.list_tags:
        tags = get_tags()
        for t in tags:
            cls = t.get("Classification_of_Tag", "")
            jn = t.get("join_name") or t.get("name", "")
            print(f"  {jn:20s} | {t['name']:25s} | class={cls}")
        print(f"\n  Total: {len(tags)} tags")
        return

    print(f"[*] Scraping mode={args.mode}, sort={args.sort}, greeting={'off' if args.no_greeting else 'on'} ...")
    bots = scrape_all(
        mode=args.mode, sort=args.sort,
        no_greeting=args.no_greeting,
        greeting_delay=args.greeting_delay,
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
