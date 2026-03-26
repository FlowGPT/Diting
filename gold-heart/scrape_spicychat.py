"""
SpicyChat AI Bot Card Scraper

Scrapes bot cards from spicychat.ai using its Typesense search API.
Supports tag filtering, pagination, and sorting — returns full data
including greetings, tags, and chat counts. No browser needed.

Usage:
  python scrape_spicychat.py                        # Top bots (by messages)
  python scrape_spicychat.py --all-tags              # Scrape top N per tag
  python scrape_spicychat.py --tag Anime             # Single tag
  python scrape_spicychat.py --tag Anime --pages 5   # 5 pages (250 * 5 = 1250 bots)
  python scrape_spicychat.py --all-tags -o data/     # Save per-tag JSONs
"""

import argparse
import json
import os
import re
import sys
import time

import requests

BASE_URL = "https://spicychat.ai"
TYPESENSE_URL = "https://etmzpxgvnid370fyp.a1.typesense.net/multi_search"
TYPESENSE_KEY = "STHKtT6jrC5z1IozTJHIeSN4qN9oL1s3"
COLLECTION = "public_characters_alias"
CDN_PREFIX = "https://cdn.nd-api.com/"

TAG_LIST = [
    "Male", "FemalePOV", "Female", "MalePOV", "Dominant", "Romantic",
    "English", "Drama", "Anime", "Fantasy", "Original Character",
    "Submissive", "Horror", "Action", "Adventure", "Multiple Characters",
    "Scenario", "Friend", "Wholesome", "Mature", "Magic", "Sadistic",
    "Fictional Media", "Partner", "Corruption", "Furry", "Bondage",
    "Game", "Comedy", "Monster", "Villain", "Yandere", "RPG", "Sci-Fi",
    "Supernatural", "Roommate", "Hero", "Tsundere", "Femboy", "Mystery",
    "Historical", "Mythological", "Omegaverse", "Tomboy",
]

PER_PAGE = 250


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Content-Type": "application/json",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/",
    })
    return session


def _search(
    session: requests.Session,
    tag: str | None = None,
    page: int = 1,
    per_page: int = PER_PAGE,
    sort_by: str = "num_messages:desc",
) -> dict:
    search = {
        "collection": COLLECTION,
        "q": "*",
        "query_by": "name",
        "sort_by": sort_by,
        "per_page": per_page,
        "page": page,
    }
    if tag:
        search["filter_by"] = f"tags:=[`{tag}`]"

    resp = session.post(
        TYPESENSE_URL,
        params={"use_cache": "true", "x-typesense-api-key": TYPESENSE_KEY},
        json={"searches": [search]},
        timeout=20,
    )
    resp.raise_for_status()
    return resp.json()["results"][0]


def _normalize_bot(doc: dict) -> dict:
    avatar = doc.get("avatar_url", "")
    if avatar and not avatar.startswith("http"):
        avatar = CDN_PREFIX + avatar

    return {
        "id": doc.get("character_id", ""),
        "name": doc.get("name", ""),
        "brief": doc.get("title", ""),
        "greeting": doc.get("greeting", ""),
        "tags": doc.get("tags", []),
        "total_chat_count": doc.get("num_messages", 0),
        "avatar_url": avatar,
        "creator": doc.get("creator_username", ""),
        "creator_id": doc.get("creator_user_id", ""),
        "chat_url": f"{BASE_URL}/chat/{doc['character_id']}" if doc.get("character_id") else "",
        "is_nsfw": doc.get("is_nsfw", False),
        "rating": doc.get("rating_score", 0),
        "language": doc.get("language", ""),
    }


def scrape_tag(
    tag: str | None = None,
    pages: int = 1,
    per_page: int = PER_PAGE,
    session: requests.Session | None = None,
) -> list[dict]:
    """Fetch bots for a tag with real pagination."""
    sess = session or _make_session()
    seen: dict[str, dict] = {}

    for p in range(1, pages + 1):
        try:
            result = _search(sess, tag=tag, page=p, per_page=per_page)
        except Exception as e:
            print(f"  [!] API error (page {p}): {e}", file=sys.stderr)
            break

        hits = result.get("hits", [])
        if not hits:
            break

        for h in hits:
            bot = _normalize_bot(h["document"])
            if bot["id"] and bot["id"] not in seen:
                seen[bot["id"]] = bot

        if len(hits) < per_page:
            break

    return list(seen.values())


def get_tags(session: requests.Session | None = None) -> list[dict]:
    """Fetch all tags with counts from the facet API."""
    sess = session or _make_session()
    search = {
        "collection": COLLECTION,
        "q": "*",
        "query_by": "name",
        "per_page": 0,
        "page": 1,
        "facet_by": "tags",
        "max_facet_values": 100,
    }
    resp = sess.post(
        TYPESENSE_URL,
        params={"use_cache": "true", "x-typesense-api-key": TYPESENSE_KEY},
        json={"searches": [search]},
        timeout=20,
    )
    resp.raise_for_status()
    r = resp.json()["results"][0]
    for fc in r.get("facet_counts", []):
        if fc["field_name"] == "tags":
            return fc["counts"]
    return []


def scrape_all_tags(
    output_dir: str = "spicychat_tags",
    pages_per_tag: int = 1,
    tag_delay: float = 1.0,
) -> dict[str, list[dict]]:
    """Scrape bots for every tag. Returns {tag_name: [bots]}."""
    os.makedirs(output_dir, exist_ok=True)
    session = _make_session()
    all_results: dict[str, list[dict]] = {}
    total = len(TAG_LIST)

    for idx, tag in enumerate(TAG_LIST, 1):
        print(f"\n{'=' * 60}")
        print(f"[{idx}/{total}] Tag: {tag}")
        print(f"{'=' * 60}")

        bots = scrape_tag(tag=tag, pages=pages_per_tag, session=session)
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


def main():
    parser = argparse.ArgumentParser(description="Scrape SpicyChat AI bot cards")
    parser.add_argument("--all-tags", action="store_true",
                        help="Scrape all tags")
    parser.add_argument("--tag", type=str, default=None,
                        help="Tag to scrape")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output path — directory for --all-tags, file for single")
    parser.add_argument("--pages", type=int, default=1,
                        help="Pages per tag (250 bots/page, default=1)")
    parser.add_argument("--tag-delay", type=float, default=1.0,
                        help="Delay between tags in seconds (default=1)")
    parser.add_argument("--list-tags", action="store_true",
                        help="List all available tags with counts")
    args = parser.parse_args()

    if args.list_tags:
        tags = get_tags()
        for t in tags:
            print(f"  {t['value']}: {t['count']:,}")
        return

    if args.all_tags:
        scrape_all_tags(
            output_dir=args.output or "spicychat_tags",
            pages_per_tag=args.pages,
            tag_delay=args.tag_delay,
        )
        return

    tag = args.tag
    label = tag or "all (no filter)"
    print(f"[*] Scraping '{label}' ({args.pages} page(s), {PER_PAGE}/page) ...")
    bots = scrape_tag(tag=tag, pages=args.pages)
    print(f"[+] Got {len(bots)} bots")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved to {args.output}")
    else:
        _print_summary(bots)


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


if __name__ == "__main__":
    main()
