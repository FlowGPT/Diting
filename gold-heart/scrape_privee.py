"""
Privee AI Bot Card Scraper

Scrapes bot cards from app.priveeai.com.
Data is fetched from a public GitHub-hosted JSON — no auth or Cloudflare needed.

Usage:
  python scrape_privee.py                    # All SFW bots
  python scrape_privee.py --mode all         # SFW + NSFW
  python scrape_privee.py --mode nsfw        # NSFW only
  python scrape_privee.py -o bots.json       # Save to file
  python scrape_privee.py --list-tags        # Show all tags
"""

import argparse
import json
import sys

import requests

BASE_URL = "https://app.priveeai.com"
STORAGE_PREFIX = "https://storage.googleapis.com/privee-web.appspot.com/"
DATA_URLS = {
    "sfw": "https://raw.githubusercontent.com/privee404/privee-app-data/main/allPublicSafe.json",
    "all": "https://raw.githubusercontent.com/privee404/privee-app-data/main/allPublic.json",
}

TAG_LIST = [
    "Fantasy", "RPG", "Romance", "Anime", "Action", "Adventure",
    "Comedy", "Drama", "Horror", "Mystery", "Slice-of-life",
    "Science-fiction", "Historical", "Games", "Thriller",
    "Fan-fiction", "assistant", "Education",
]


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
    })
    return session


def _normalize_bot(b: dict) -> dict:
    stats = b.get("stats") or {}
    tags = b.get("tags") or []

    tips = b.get("bot_tip") or []
    greeting = tips[0].strip() if tips and isinstance(tips[0], str) else ""

    avatar = b.get("profile_url", "")
    if avatar and not avatar.startswith("http"):
        avatar = STORAGE_PREFIX + avatar

    msg_count = (
        stats.get("chat_messages", 0)
        or stats.get("messageCount", 0)
        or 0
    )
    chat_count = stats.get("chats", 0) or stats.get("chatCount", 0) or 0

    return {
        "id": b.get("id", ""),
        "name": b.get("name", ""),
        "brief": b.get("bio", ""),
        "greeting": greeting,
        "tags": tags,
        "total_chat_count": msg_count,
        "chat_count": chat_count,
        "avatar_url": avatar,
        "creator": b.get("creator", ""),
        "creator_id": "",
        "chat_url": f"{BASE_URL}/{b.get('username', '')}" if b.get("username") else "",
        "is_nsfw": b.get("nsfw", False),
        "description": b.get("description", ""),
    }


def scrape_all(
    mode: str = "sfw",
    session: requests.Session | None = None,
) -> list[dict]:
    """Fetch all bots from the GitHub JSON."""
    sess = session or _make_session()

    url = DATA_URLS.get(mode)
    if not url:
        url = DATA_URLS["all"]

    resp = sess.get(url, timeout=30)
    resp.raise_for_status()
    raw = resp.json()

    if mode == "nsfw":
        all_raw = sess.get(DATA_URLS["all"], timeout=30).json()
        safe_ids = {b.get("id") for b in raw}
        raw = [b for b in all_raw if b.get("id") not in safe_ids]

    bots = [_normalize_bot(b) for b in raw if b.get("id")]
    return bots


def _print_summary(bots: list[dict]):
    print(f"\n{'=' * 60}")
    print(f"Total: {len(bots)} bots")
    with_greeting = sum(1 for b in bots if b.get("greeting"))
    print(f"With greeting: {with_greeting}")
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
    parser = argparse.ArgumentParser(description="Scrape Privee AI bot cards")
    parser.add_argument("--mode", type=str, default="sfw",
                        choices=["sfw", "nsfw", "all"],
                        help="Content mode (default=sfw)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output file path")
    parser.add_argument("--list-tags", action="store_true",
                        help="List all unique tags")
    args = parser.parse_args()

    if args.list_tags:
        bots = scrape_all(mode="all")
        tag_counts: dict[str, int] = {}
        for b in bots:
            for t in b.get("tags", []):
                tag_counts[t] = tag_counts.get(t, 0) + 1
        for tag, cnt in sorted(tag_counts.items(), key=lambda x: -x[1])[:50]:
            print(f"  {tag:30s} {cnt:>5}")
        print(f"\n  Total unique tags: {len(tag_counts)}")
        return

    print(f"[*] Scraping mode={args.mode} ...")
    bots = scrape_all(mode=args.mode)
    print(f"[+] Got {len(bots)} bots")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved to {args.output}")
    else:
        _print_summary(bots)


if __name__ == "__main__":
    main()
