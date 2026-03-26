"""
SeaArt AI Character Scraper

Scrapes character cards from seaart.ai.
API is public — no auth or Cloudflare bypass needed.

List endpoint returns basic info; detail endpoint returns full info
including greeting (first_msg), intro, categories, etc.

Usage:
  python scrape_seaart.py                         # Scrape all (newest first)
  python scrape_seaart.py --pages 10              # First 10 pages only
  python scrape_seaart.py --keyword anime         # Search by keyword
  python scrape_seaart.py --no-greeting           # Skip detail fetch
  python scrape_seaart.py --greeting-delay 0.5    # Delay between detail fetches
  python scrape_seaart.py -o bots.json            # Save to file
  python scrape_seaart.py --list-tags             # Show categories from sample
"""

import argparse
import json
import sys
import time

import requests

BASE_URL = "https://www.seaart.ai"
LIST_API = f"{BASE_URL}/api/v1/square/v3/character/list"
DETAIL_API = f"{BASE_URL}/api/v1/character/detail"
PER_PAGE = 20

CATEGORY_LIST = [
    "Female", "Anime", "Romance", "Fantasy", "Role-Play", "Cute",
    "Scenario", "Realism", "Domina", "love", "Comedy", "Yandere",
    "Humanoid", "OC", "Furry", "Historical", "Vtuber",
    "Size Difference", "Male", "Non-binary", "Celebrity", "Otome",
    "Femdom", "Fan Character", "Multiple", "Horror", "Game Character",
    "Religion", "Monster Girl", "Film & TV", "AI Assistant", "Book",
    "LGBTQ+", "Virtualidol",
]


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
    })
    return session


def _fetch_page(
    page: int,
    keyword: str = "",
    session: requests.Session | None = None,
) -> tuple[list[dict], bool]:
    sess = session or _make_session()
    body: dict = {"page": page, "page_size": PER_PAGE}
    if keyword:
        body["keyword"] = keyword
    resp = sess.post(LIST_API, json=body, timeout=20)
    resp.raise_for_status()
    data = resp.json().get("data") or {}
    items = data.get("items") or []
    has_more = data.get("has_more", False)
    return items, has_more


def _fetch_detail(
    char_id: str,
    session: requests.Session | None = None,
) -> dict | None:
    sess = session or _make_session()
    try:
        resp = sess.post(DETAIL_API, json={"id": char_id}, timeout=20)
        resp.raise_for_status()
        return resp.json().get("data")
    except Exception:
        return None


def _normalize_bot(raw: dict, detail: dict | None = None) -> dict:
    stat = raw.get("stat") or {}
    author = raw.get("author") or {}
    cover = raw.get("cover") or {}

    categories = []
    greeting = ""
    intro = ""
    description = raw.get("description", "") or raw.get("sub_title", "")

    if detail:
        greeting = detail.get("first_msg", "") or ""
        intro = detail.get("intro", "") or ""
        description = detail.get("evaluation", "") or description
        categories = [c.get("name", "") for c in (detail.get("categories") or [])]
        stat = detail.get("stat") or stat
        author = detail.get("author") or author

    avatar_url = cover.get("url", "")
    if detail and detail.get("original_cover"):
        avatar_url = detail["original_cover"].get("url", "") or avatar_url

    return {
        "id": raw.get("id", ""),
        "name": raw.get("title", "") or (detail or {}).get("name", ""),
        "brief": description,
        "greeting": greeting,
        "tags": categories,
        "total_chat_count": stat.get("num_of_view", 0) or 0,
        "likes": stat.get("num_of_like", 0) or 0,
        "rating": stat.get("rating", 0) or 0,
        "avatar_url": avatar_url,
        "creator": author.get("name", ""),
        "creator_id": author.get("id", ""),
        "chat_url": f"{BASE_URL}/character/details/{raw.get('id', '')}",
        "gender": raw.get("gender", "") or (detail or {}).get("gender", ""),
        "intro": intro,
    }


def scrape_all(
    keyword: str = "",
    max_pages: int = 0,
    no_greeting: bool = False,
    greeting_delay: float = 0.3,
    session: requests.Session | None = None,
    on_batch: callable = None,
) -> list[dict]:
    """Scrape all characters, optionally enriching with detail data."""
    sess = session or _make_session()
    all_bots: list[dict] = []
    page = 1
    seen_ids: set[str] = set()

    while True:
        if max_pages and page > max_pages:
            break

        try:
            items, has_more = _fetch_page(page, keyword=keyword, session=sess)
        except Exception as e:
            print(f"  [!] Page {page} error: {e}", flush=True)
            break

        if not items:
            break

        batch: list[dict] = []
        for raw in items:
            cid = raw.get("id", "")
            if not cid or cid in seen_ids:
                continue
            seen_ids.add(cid)

            detail = None
            if not no_greeting:
                detail = _fetch_detail(cid, session=sess)
                if greeting_delay > 0:
                    time.sleep(greeting_delay)

            bot = _normalize_bot(raw, detail)
            batch.append(bot)

        all_bots.extend(batch)

        if on_batch:
            on_batch(batch)

        if not has_more:
            break

        page += 1
        time.sleep(0.2)

    return all_bots


def _print_summary(bots: list[dict]):
    print(f"\n{'=' * 60}")
    print(f"Total: {len(bots)} bots")
    with_greeting = sum(1 for b in bots if b.get("greeting"))
    print(f"With greeting: {with_greeting}")
    print(f"{'=' * 60}")
    for i, b in enumerate(bots[:10], 1):
        print(f"\n--- Bot {i} ---")
        print(f"  Name:    {b.get('name', 'N/A')}")
        print(f"  ID:      {b.get('id', 'N/A')[:30]}")
        brief = b.get("brief", "")
        if brief:
            print(f"  Brief:   {brief[:80]}{'...' if len(brief) > 80 else ''}")
        greeting = b.get("greeting", "")
        if greeting:
            print(f"  Greeting:{greeting[:100]}{'...' if len(greeting) > 100 else ''}")
        tags = b.get("tags", [])
        if tags:
            print(f"  Tags:    {', '.join(tags[:6])}")
        gender = b.get("gender", "")
        if gender:
            print(f"  Gender:  {gender}")
        creator = b.get("creator", "")
        if creator:
            print(f"  Creator: {creator}")
        url = b.get("chat_url", "")
        if url:
            print(f"  URL:     {url}")
    if len(bots) > 10:
        print(f"\n  ... and {len(bots) - 10} more bots")
    print()


def main():
    parser = argparse.ArgumentParser(description="Scrape SeaArt AI characters")
    parser.add_argument("--keyword", type=str, default="",
                        help="Search keyword")
    parser.add_argument("--pages", type=int, default=0,
                        help="Max pages to scrape (0=all)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output file path")
    parser.add_argument("--no-greeting", action="store_true",
                        help="Skip detail fetch (no greeting/intro)")
    parser.add_argument("--greeting-delay", type=float, default=0.3,
                        help="Delay between detail fetches (default=0.3s)")
    parser.add_argument("--list-tags", action="store_true",
                        help="Show categories from a sample of bots")
    args = parser.parse_args()

    if args.list_tags:
        print("[*] Fetching sample to discover categories ...")
        bots = scrape_all(max_pages=5, no_greeting=False, greeting_delay=0.1)
        tag_counts: dict[str, int] = {}
        for b in bots:
            for t in b.get("tags", []):
                tag_counts[t] = tag_counts.get(t, 0) + 1
        for tag, cnt in sorted(tag_counts.items(), key=lambda x: -x[1])[:50]:
            print(f"  {tag:30s} {cnt:>5}")
        print(f"\n  Total unique categories: {len(tag_counts)}")
        print(f"\n  Predefined CATEGORY_LIST ({len(CATEGORY_LIST)} entries):")
        for c in CATEGORY_LIST:
            print(f"    - {c}")
        return

    print(f"[*] Scraping SeaArt characters"
          f"{' keyword=' + args.keyword if args.keyword else ''}"
          f"{' pages=' + str(args.pages) if args.pages else ' (all)'}"
          f" greeting={'off' if args.no_greeting else 'on'} ...")

    bots = scrape_all(
        keyword=args.keyword,
        max_pages=args.pages,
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
