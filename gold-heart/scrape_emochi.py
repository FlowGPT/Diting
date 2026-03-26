"""
Emochi AI Bot Card Scraper

Scrapes bot cards from emochi.com via its backend API.
Uses /prompt/homepage for paginated feed (Explore) and
/prompt/v2/filter for tag-based filtering.

Usage:
  python scrape_emochi.py                        # Explore feed (paginated)
  python scrape_emochi.py --all-tags             # Scrape ALL tags via filter API
  python scrape_emochi.py --tag Romance          # Scrape one tag
  python scrape_emochi.py --all-tags -o data/    # Per-tag JSONs to data/
  python scrape_emochi.py --max-pages 50         # Limit pagination depth
"""

import argparse
import json
import os
import re
import sys
import time

import requests

BASE_URL = "https://emochi.com"
API_BASE = "https://emochi-backend-k8s.flowgpt.com"
PAGE_SIZE = 60

TAG_LIST = [
    "Explore", "Drama", "Loyal", "Fictional", "Student", "Novel",
    "Naughty", "Slice of Life", "Possessive", "Romance", "Protective",
    "Love Interest", "Friend", "Stranger", "Supernatural", "Potential Love",
    "Psychological", "Comedy", "Friendly", "School", "Growth",
    "Secretive", "Smart", "Arrogant", "RPG", "Gentle", "Mature",
    "Family", "Kind", "Manipulative", "Adventure", "Violent",
    "Emotional", "Strong-willed", "Dominant", "Shy", "Mafia",
    "Classmate", "Introverted", "Spouse", "Friendship", "Protector",
    "Enemy", "Fantasy", "Jealous", "Boyfriend", "BL", "Yandere",
    "Romantic Partner", "Leader", "Sub-human", "Noble", "Husband",
    "Adventurer", "Rich", "Hostile", "Kidnapper", "Sarcastic",
    "Conflict", "Forbidden Love", "Strict", "Rival", "Suspense",
    "Horror", "CEO", "Hero", "Sibling", "Parent", "Idol", "Bully",
    "Athlete", "Lover",
]

_tag_path_cache: dict[str, list[str]] = {}


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "platform": "web",
    })
    return session


def _fetch_tag_paths(session: requests.Session) -> dict[str, list[str]]:
    """Fetch tag name → path mapping from the RSC flight data."""
    global _tag_path_cache
    if _tag_path_cache:
        return _tag_path_cache

    try:
        resp = session.get(BASE_URL + "/", headers={"RSC": "1", "Next-Url": "/"}, timeout=30)
        resp.raise_for_status()
    except Exception:
        return {}

    for match in re.finditer(r'"name":"([^"]+)"[^}]*?"path":\[([^\]]+)\]', resp.text):
        name = match.group(1)
        try:
            path = json.loads(f"[{match.group(2)}]")
            _tag_path_cache[name] = path
        except json.JSONDecodeError:
            pass

    return _tag_path_cache


def _normalize_bot(p: dict) -> dict:
    tags = [t.get("name", "") for t in (p.get("Tag") or []) if isinstance(t, dict)]
    author = p.get("User") or {}

    return {
        "id": p.get("id", ""),
        "name": p.get("title", ""),
        "brief": p.get("description", ""),
        "greeting": p.get("welcomeMessage", ""),
        "tags": tags,
        "total_chat_count": p.get("conversationCount", 0),
        "avatar_url": p.get("thumbnailURL", "") or p.get("coverURL", ""),
        "background_url": p.get("backgroundURL", ""),
        "creator": author.get("name", ""),
        "creator_id": author.get("id", ""),
        "chat_url": f"{BASE_URL}/chat/{p['uri']}" if p.get("uri") else "",
    }


def scrape_explore(
    session: requests.Session | None = None,
    max_pages: int = 100,
    on_batch: callable = None,
    page_delay: float = 0.5,
) -> list[dict]:
    """Scrape the Explore feed via /prompt/homepage with pagination."""
    sess = session or _make_session()
    seen: dict[str, dict] = {}
    empty_streak = 0

    for page in range(max_pages):
        skip = page * PAGE_SIZE
        try:
            resp = sess.get(
                f"{API_BASE}/prompt/homepage",
                params={"feedType": "MOBILE_COLD_START", "take": str(PAGE_SIZE), "skip": str(skip)},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  [!] Page {page} error: {e}", file=sys.stderr, flush=True)
            break

        prompts = data.get("prompts", [])
        if not prompts:
            break

        batch = []
        for p in prompts:
            bot = _normalize_bot(p)
            if bot["id"] and bot["id"] not in seen:
                seen[bot["id"]] = bot
                batch.append(bot)

        if on_batch and batch:
            on_batch(batch)

        if not batch:
            empty_streak += 1
            if empty_streak >= 3:
                break
        else:
            empty_streak = 0

        if not data.get("hasMore"):
            break

        if page_delay > 0:
            time.sleep(page_delay)

    return list(seen.values())


def scrape_tag(
    tag: str = "Explore",
    rounds: int = 1,
    session: requests.Session | None = None,
    max_pages: int = 100,
    on_batch: callable = None,
    page_delay: float = 0.5,
) -> list[dict]:
    """
    Scrape bots for a specific tag.
    'Explore' uses the homepage feed; other tags use /prompt/v2/filter.
    """
    sess = session or _make_session()

    if tag == "Explore":
        return scrape_explore(sess, max_pages=max_pages, on_batch=on_batch, page_delay=page_delay)

    tag_paths = _fetch_tag_paths(sess)
    path = tag_paths.get(tag)
    if not path:
        path = ["V4", "Character", tag]

    seen: dict[str, dict] = {}
    empty_streak = 0

    for page in range(max_pages):
        skip = page * PAGE_SIZE
        try:
            resp = sess.post(
                f"{API_BASE}/prompt/v2/filter",
                json={
                    "take": str(PAGE_SIZE),
                    "skip": str(skip),
                    "tags": [path],
                    "nsfw": "false",
                    "rerankBy": "ctr",
                    "tagsRelation": "or",
                    "from": "explore",
                    "deviceType": "mobile",
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  [!] {tag} page {page} error: {e}", file=sys.stderr, flush=True)
            break

        prompts = data.get("prompts", [])
        if not prompts:
            break

        batch = []
        for p in prompts:
            bot = _normalize_bot(p)
            if bot["id"] and bot["id"] not in seen:
                seen[bot["id"]] = bot
                batch.append(bot)

        if on_batch and batch:
            on_batch(batch)

        if not batch:
            empty_streak += 1
            if empty_streak >= 3:
                break
        else:
            empty_streak = 0

        has_more = data.get("hasMore", len(prompts) >= PAGE_SIZE)
        if not has_more:
            break

        if page_delay > 0:
            time.sleep(page_delay)

    return list(seen.values())


def scrape_all_tags(
    output_dir: str = "emochi_tags",
    rounds: int = 1,
    tag_delay: float = 2.0,
    max_pages: int = 100,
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

        bots = scrape_tag(tag=tag, rounds=rounds, session=session, max_pages=max_pages)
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
    parser = argparse.ArgumentParser(description="Scrape Emochi AI bot cards")
    parser.add_argument("--all-tags", action="store_true",
                        help="Scrape all tags")
    parser.add_argument("--tag", type=str, default="Explore",
                        help="Tag to scrape (default: Explore)")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output path — directory for --all-tags, file for single")
    parser.add_argument("--rounds", type=int, default=1,
                        help="(Legacy) Rounds per tag")
    parser.add_argument("--max-pages", type=int, default=100,
                        help="Max pages to fetch per tag (default=100)")
    parser.add_argument("--tag-delay", type=float, default=2.0,
                        help="Delay between tags in seconds (default=2)")
    args = parser.parse_args()

    if args.all_tags:
        scrape_all_tags(
            output_dir=args.output or "emochi_tags",
            rounds=args.rounds,
            tag_delay=args.tag_delay,
            max_pages=args.max_pages,
        )
        return

    print(f"[*] Scraping tag '{args.tag}' (max {args.max_pages} pages) ...")
    bots = scrape_tag(tag=args.tag, rounds=args.rounds, max_pages=args.max_pages)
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
