"""
Character.AI Scraper

Scrapes character cards from character.ai.
Requires authentication — pass your web-next-auth cookie value or API token.

Three modes:
  1. "curated"  — scrape all curated category characters (~500 chars, fast)
  2. "search"   — keyword search with cursor pagination (100 chars/page)
  3. "tags"     — scrape via neo API by tag (~950 chars/tag, best avatar URLs)

Usage:
  python scrape_characterai.py --token "671871e..." --mode tags             # Tag mode (recommended)
  python scrape_characterai.py --cookie "Fe26.2*1*..."                      # Curated mode
  python scrape_characterai.py --cookie "Fe26.2*1*..." --mode search --query "anime"
  python scrape_characterai.py --cookie "Fe26.2*1*..." -o bots.json
  python scrape_characterai.py --cookie "Fe26.2*1*..." --list-categories
"""

import argparse
import json
import sys
import time
import urllib.parse

import requests

BASE_URL = "https://character.ai"
CDN_URL = "https://characterai.io"
NEO_API = "https://neo.character.ai/recommendation/v1/characters_with_tag"
CURATED_API = "https://plus.character.ai/chat/curated_categories/characters/"
CATEGORIES_API = "https://plus.character.ai/chat/character/categories/"
SEARCH_API = f"{BASE_URL}/api/trpc/search.search"

SEARCH_QUERIES = [
    "anime", "romance", "fantasy", "game", "horror", "comedy",
    "adventure", "rpg", "school", "villain", "superhero", "sci-fi",
    "vampire", "demon", "angel", "dragon", "princess", "detective",
    "zombie", "pirate", "ninja", "samurai", "alien", "robot",
    "witch", "wizard", "elf", "werewolf", "ghost", "king",
]

TAG_LIST = [
    "Anime", "Romance", "Game", "Horror", "Comedy", "Fantasy",
    "VTuber", "Villain", "Helper", "Assistant", "Action", "Adventure",
    "Drama", "Sci-Fi", "Mystery", "School", "Superhero", "History",
    "Animals", "Religion", "Philosophy", "Politics", "Science",
    "Language", "Discussion", "Education", "Music", "Books", "Movies",
    "Sports",
]

CATEGORY_LIST: list[str] = []


def _make_session(cookie: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/146.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
    })
    session.cookies.set("web-next-auth", cookie, domain=".character.ai")
    return session


def _make_neo_session(token: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/146.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
        "Authorization": f"Token {token}",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/",
    })
    return session


def _avatar_url(filename: str) -> str:
    if not filename:
        return ""
    if filename.startswith("http"):
        return filename
    return f"{CDN_URL}/i/200/static/avatars/{filename}"


def _normalize_tag(raw: dict, tag: str = "") -> dict:
    return {
        "id": raw.get("external_id", ""),
        "name": raw.get("participant__name", "") or raw.get("name", ""),
        "brief": raw.get("title", ""),
        "description": raw.get("description", ""),
        "greeting": raw.get("greeting", ""),
        "tags": [tag] if tag else [],
        "total_chat_count": raw.get("participant__num_interactions", 0) or 0,
        "avatar_url": _avatar_url(raw.get("avatar_file_name", "")),
        "creator": raw.get("user__username", ""),
        "creator_id": str(raw.get("user_id", "")),
        "chat_url": f"{BASE_URL}/chat/{raw.get('external_id', '')}",
    }


def _normalize_curated(raw: dict, category: str = "") -> dict:
    return {
        "id": raw.get("external_id", ""),
        "name": raw.get("participant__name", "") or raw.get("title", ""),
        "brief": raw.get("title", ""),
        "greeting": raw.get("greeting", ""),
        "tags": [category] if category else [],
        "total_chat_count": raw.get("participant__num_interactions", 0) or 0,
        "likes": raw.get("upvotes", 0) or 0,
        "avatar_url": _avatar_url(raw.get("avatar_file_name", "")),
        "creator": raw.get("user__username", ""),
        "creator_id": "",
        "chat_url": f"{BASE_URL}/chat/{raw.get('external_id', '')}",
    }


def _normalize_search(raw: dict) -> dict:
    tags_str = raw.get("tags", "")
    tag_list = [t for t in tags_str.split() if t and t != "all"] if isinstance(tags_str, str) else []

    return {
        "id": raw.get("external_id", ""),
        "name": raw.get("name", "") or raw.get("participant__name", ""),
        "brief": raw.get("title", ""),
        "description": raw.get("description", ""),
        "greeting": raw.get("greeting", ""),
        "tags": tag_list,
        "total_chat_count": raw.get("num_interactions", 0) or 0,
        "num_chats": raw.get("num_chats", 0) or 0,
        "likes": raw.get("num_likes", 0) or 0,
        "avatar_url": _avatar_url(raw.get("avatar_file_name", "")),
        "creator": raw.get("user__username", ""),
        "creator_id": str(raw.get("user_id", "")),
        "chat_url": f"{BASE_URL}/chat/{raw.get('external_id', '')}",
        "gender": raw.get("gender", ""),
        "language": raw.get("primary_language", ""),
    }


def scrape_tag_chars(
    tag: str,
    session: requests.Session,
    on_batch: callable = None,
) -> list[dict]:
    """Fetch characters for one tag via the neo recommendation API."""
    url = f"{NEO_API}/{tag}"
    try:
        resp = session.get(url, timeout=30)
        resp.raise_for_status()
        chars = resp.json().get("characters", [])
    except Exception as e:
        print(f"  [!] Tag {tag} error: {e}", flush=True)
        return []

    batch = [_normalize_tag(raw, tag) for raw in chars if raw.get("external_id")]
    if on_batch and batch:
        on_batch(batch)
    return batch


def scrape_all_tags(
    tags: list[str] | None = None,
    session: requests.Session | None = None,
    token: str = "",
    on_batch: callable = None,
    tag_delay: float = 1.0,
) -> list[dict]:
    """Scrape characters across all tags via neo API, deduplicating globally."""
    if session is None:
        session = _make_neo_session(token)
    use_tags = tags or TAG_LIST
    all_bots: list[dict] = []
    seen: set[str] = set()

    for ti, tag in enumerate(use_tags):
        print(f"  [{ti+1}/{len(use_tags)}] tag={tag}", flush=True)
        chars = scrape_tag_chars(tag, session)

        new_batch = []
        for c in chars:
            if c["id"] and c["id"] not in seen:
                seen.add(c["id"])
                new_batch.append(c)
        all_bots.extend(new_batch)

        if on_batch and new_batch:
            on_batch(new_batch)

        print(f"    → {len(chars)} chars, {len(new_batch)} new (total {len(all_bots)})", flush=True)

        if ti < len(use_tags) - 1 and tag_delay > 0:
            time.sleep(tag_delay)

    return all_bots


def fetch_categories(session: requests.Session) -> list[dict]:
    resp = session.get(CATEGORIES_API, timeout=20)
    resp.raise_for_status()
    return resp.json().get("categories", [])


def scrape_curated(
    session: requests.Session,
    on_batch: callable = None,
) -> list[dict]:
    resp = session.get(CURATED_API, timeout=30)
    resp.raise_for_status()
    data = resp.json().get("characters_by_curated_category", {})

    all_bots: list[dict] = []
    seen: set[str] = set()

    for category, chars in data.items():
        batch: list[dict] = []
        for raw in chars:
            cid = raw.get("external_id", "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            batch.append(_normalize_curated(raw, category))
        all_bots.extend(batch)
        if on_batch and batch:
            on_batch(batch)

    return all_bots


def search_page(
    query: str,
    cursor: str = "",
    session: requests.Session | None = None,
) -> tuple[list[dict], str | None]:
    inp: dict = {"searchQuery": query}
    if cursor:
        inp["cursor"] = cursor
    encoded = urllib.parse.quote(json.dumps({"json": inp}))
    url = f"{SEARCH_API}?input={encoded}"

    resp = session.get(url, timeout=30)
    resp.raise_for_status()
    result = resp.json().get("result", {}).get("data", {}).get("json", {})
    chars = result.get("characters", [])
    next_cursor = result.get("nextCursor")
    return chars, next_cursor


def scrape_search(
    query: str,
    max_pages: int = 0,
    session: requests.Session | None = None,
    on_batch: callable = None,
    page_delay: float = 0.3,
) -> list[dict]:
    all_bots: list[dict] = []
    seen: set[str] = set()
    cursor = ""
    page = 0

    while True:
        page += 1
        if max_pages and page > max_pages:
            break

        try:
            chars, next_cursor = search_page(query, cursor=cursor, session=session)
        except Exception as e:
            print(f"  [!] Search page {page} error: {e}", flush=True)
            break

        if not chars:
            break

        batch: list[dict] = []
        for raw in chars:
            cid = raw.get("external_id", "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            batch.append(_normalize_search(raw))

        all_bots.extend(batch)
        if on_batch and batch:
            on_batch(batch)

        if not next_cursor:
            break
        cursor = next_cursor

        if page_delay > 0:
            time.sleep(page_delay)

    return all_bots


def scrape_multi_search(
    queries: list[str],
    max_pages_per_query: int = 5,
    session: requests.Session | None = None,
    on_batch: callable = None,
    query_delay: float = 1.0,
    page_delay: float = 0.3,
) -> list[dict]:
    global_seen: set[str] = set()
    all_bots: list[dict] = []

    for qi, query in enumerate(queries):
        print(f"  [{qi+1}/{len(queries)}] query={query!r}", flush=True)

        def _dedup_batch(batch):
            new = [b for b in batch if b["id"] not in global_seen]
            for b in new:
                global_seen.add(b["id"])
            if on_batch and new:
                on_batch(new)

        bots = scrape_search(
            query=query,
            max_pages=max_pages_per_query,
            session=session,
            on_batch=_dedup_batch,
            page_delay=page_delay,
        )

        new_bots = [b for b in bots if b["id"] not in global_seen or b["id"] in {b2["id"] for b2 in all_bots}]
        all_bots.extend(b for b in bots if b["id"] in global_seen)

        if qi < len(queries) - 1 and query_delay > 0:
            time.sleep(query_delay)

    return all_bots


def main():
    parser = argparse.ArgumentParser(description="Scrape character.ai characters")
    parser.add_argument("--cookie", default="", help="web-next-auth cookie value")
    parser.add_argument("--token", default="", help="API token for neo endpoint")
    parser.add_argument("--mode", choices=["curated", "search", "tags"], default="tags",
                        help="Scraping mode (default: tags)")
    parser.add_argument("--query", "-q", type=str, default="",
                        help="Search query (comma-separated for multi-search)")
    parser.add_argument("--pages", type=int, default=5,
                        help="Max pages per query (default=5, 100 chars/page)")
    parser.add_argument("--page-delay", type=float, default=0.3,
                        help="Delay between pages (default=0.3s)")
    parser.add_argument("--query-delay", type=float, default=1.0,
                        help="Delay between queries in multi-search (default=1s)")
    parser.add_argument("--tag-delay", type=float, default=1.0,
                        help="Delay between tags (default=1s)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output file path")
    parser.add_argument("--list-categories", action="store_true",
                        help="List available categories")
    args = parser.parse_args()

    if args.mode == "tags":
        if not args.token:
            print("[!] --token required for tags mode", file=sys.stderr)
            sys.exit(1)
        print(f"[*] Scraping by tags ({len(TAG_LIST)} tags) ...", flush=True)
        bots = scrape_all_tags(token=args.token, tag_delay=args.tag_delay)
        print(f"[+] Got {len(bots)} unique characters", flush=True)
    else:
        if not args.cookie:
            print("[!] --cookie required for curated/search mode", file=sys.stderr)
            sys.exit(1)
        session = _make_session(args.cookie)

        if args.list_categories:
            cats = fetch_categories(session)
            for c in cats:
                print(f"  {c['name']}: {c.get('description', '')}")
            return

        if args.mode == "curated":
            print("[*] Scraping curated characters ...", flush=True)
            bots = scrape_curated(session)
            print(f"[+] Got {len(bots)} curated characters", flush=True)
        else:
            queries = [q.strip() for q in args.query.split(",") if q.strip()] if args.query else SEARCH_QUERIES
            if len(queries) == 1:
                print(f"[*] Searching for {queries[0]!r} (max {args.pages} pages) ...", flush=True)
                bots = scrape_search(
                    queries[0], max_pages=args.pages, session=session,
                    page_delay=args.page_delay,
                )
            else:
                print(f"[*] Multi-search: {len(queries)} queries, {args.pages} pages each ...", flush=True)
                bots = scrape_multi_search(
                    queries, max_pages_per_query=args.pages, session=session,
                    query_delay=args.query_delay, page_delay=args.page_delay,
                )
            print(f"[+] Got {len(bots)} characters", flush=True)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved to {args.output}")
    else:
        _print_summary(bots)


def _print_summary(bots: list[dict]):
    print(f"\n{'=' * 60}")
    print(f"Total: {len(bots)} characters")
    print(f"{'=' * 60}")
    for i, b in enumerate(bots[:10], 1):
        print(f"\n--- Character {i} ---")
        print(f"  Name:    {b.get('name', 'N/A')}")
        print(f"  ID:      {b.get('id', 'N/A')[:30]}")
        brief = b.get("brief", "")
        if brief:
            print(f"  Brief:   {brief[:80]}{'...' if len(brief) > 80 else ''}")
        greeting = b.get("greeting", "")
        if greeting:
            g = greeting.replace("\n", " ")[:100]
            print(f"  Greeting:{g}{'...' if len(greeting) > 100 else ''}")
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
        print(f"\n  ... and {len(bots) - 10} more characters")
    print()


if __name__ == "__main__":
    main()
