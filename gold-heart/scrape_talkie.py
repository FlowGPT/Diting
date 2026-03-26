"""
Talkie AI Bot Card Scraper

Scrapes bot cards from talkie-ai.com/for-you using Next.js SSR payload.
Supports scraping all category tabs, with per-tab JSON output.
The opening message (prologue) is included in the SSR data — no extra requests needed.

Usage:
  python scrape_talkie.py                      # Featured tab only
  python scrape_talkie.py --all-tabs           # Scrape ALL tabs
  python scrape_talkie.py --tab "Anime & Game" # Scrape one specific tab
  python scrape_talkie.py --all-tabs -o data/  # Save per-tab JSONs to data/
"""

import argparse
import json
import re
import sys
import time

import requests

BASE_URL = "https://www.talkie-ai.com"
FOR_YOU_URL = f"{BASE_URL}/for-you"

TAB_MAP: dict[str, int] = {}


def _make_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    })
    return session


def _extract_next_data(html: str) -> dict | None:
    match = re.search(
        r'<script\s+id="__NEXT_DATA__"\s+type="application/json">(.*?)</script>',
        html, re.DOTALL,
    )
    if not match:
        return None
    return json.loads(match.group(1))


def _normalize_bot(bot: dict) -> dict:
    author = bot.get("author") or {}
    tags = bot.get("tags") or []
    if isinstance(tags, list):
        tags = [t.get("name", t) if isinstance(t, dict) else str(t) for t in tags]

    return {
        "id": bot.get("id"),
        "name": bot.get("name", ""),
        "description": bot.get("desc", ""),
        "greeting": bot.get("prologue", ""),
        "avatar_url": bot.get("avatarImg", ""),
        "background_url": bot.get("backgroundImg", ""),
        "connectors_count": bot.get("connectorsCount", 0),
        "followers_count": bot.get("followersCount", 0),
        "creator": author.get("user_name", ""),
        "creator_id": author.get("user_id"),
        "tags": tags,
        "chat_url": f"{BASE_URL}/chat/{_slug(bot)}" if bot.get("id") else "",
    }


def _slug(bot: dict) -> str:
    name = bot.get("name", "")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return f"{slug}-{bot['id']}" if slug else str(bot.get("id", ""))


def scrape_for_you(session: requests.Session | None = None) -> tuple[list[dict], list[dict]]:
    """
    Fetch /for-you, parse __NEXT_DATA__, return (labels, bots).
    The default tab (Featured) bots are embedded in the SSR payload.
    """
    sess = session or _make_session()
    print(f"[*] Fetching {FOR_YOU_URL} ...")
    resp = sess.get(FOR_YOU_URL, timeout=30)
    resp.raise_for_status()

    next_data = _extract_next_data(resp.text)
    if not next_data:
        print("[!] Could not find __NEXT_DATA__ in HTML", file=sys.stderr)
        return [], []

    feed = next_data.get("props", {}).get("pageProps", {}).get("serverState", {}).get("feed", {})
    labels = feed.get("labelList", [])
    items = feed.get("feedData", {}).get("itemList", [])

    global TAB_MAP
    TAB_MAP = {lab["labelName"]: lab["labelId"] for lab in labels}

    bots = [_normalize_bot(b) for b in items]
    print(f"[+] Extracted {len(bots)} bots, {len(labels)} tabs available")
    return labels, bots


def scrape_tab_api(
    label_id: int,
    session: requests.Session,
    pages: int = 1,
    page_size: int = 20,
) -> list[dict]:
    """
    Use the internal API to fetch bots for a specific tab.
    Requires device_id and user_id cookies set from a prior page visit.
    """
    user_id = session.cookies.get("user_id", "")
    device_id = session.cookies.get("device_id", "")
    is_anon = session.cookies.get("is_anonymous", "true")

    all_bots: list[dict] = []

    for page_no in range(1, pages + 1):
        url = (
            f"{BASE_URL}/weaver/api/v1/feed/get_category_feed"
            f"?user_id={user_id}&device_id={device_id}"
            f"&os=3&app_id=300&device_platform=pc"
            f"&version_code=2200000&version_name=2.20.000"
            f"&is_anonymous={is_anon}&sys_language=en"
        )
        payload = {
            "label_id": label_id,
            "page": page_no,
            "page_size": page_size,
        }
        try:
            resp = session.post(url, json=payload, timeout=20)
            data = resp.json()
        except Exception as e:
            print(f"  [!] API error page {page_no}: {e}", file=sys.stderr)
            break

        status = data.get("status")
        if status not in (0, 200, None):
            print(f"  [!] API status {status}: {data.get('msg', '')}", file=sys.stderr)
            break

        items = data.get("data", {}).get("item_list", [])
        has_more = data.get("data", {}).get("has_more", False)
        bots = [_normalize_bot(b) for b in items]
        all_bots.extend(bots)

        if not has_more:
            break

    return all_bots


def scrape_tab_ssr(
    label_id: int,
    label_name: str,
    session: requests.Session,
) -> list[dict]:
    """
    Fetch the /for-you page and parse SSR data.
    The SSR always returns the default (Featured) tab data.
    For other tabs, we fall back to parsing the HTML DOM links.
    """
    sess = session
    resp = sess.get(FOR_YOU_URL, timeout=30)
    resp.raise_for_status()

    next_data = _extract_next_data(resp.text)
    if not next_data:
        return _parse_html_cards(resp.text)

    feed = next_data.get("props", {}).get("pageProps", {}).get("serverState", {}).get("feed", {})
    items = feed.get("feedData", {}).get("itemList", [])
    return [_normalize_bot(b) for b in items]


def _parse_html_cards(html: str) -> list[dict]:
    """Fallback: parse bot cards from rendered <a> links."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    cards = []
    seen = set()

    for link in soup.select('a[href*="/chat/"]'):
        href = link.get("href", "")
        m = re.search(r"/chat/[\w-]+-(\d+)", href)
        bot_id = int(m.group(1)) if m else None

        img = link.select_one("img")
        avatar = img.get("src", "") if img else ""

        paragraphs = link.select("p")
        name = paragraphs[0].get_text(strip=True) if paragraphs else ""
        desc = paragraphs[-1].get_text(strip=True) if len(paragraphs) > 1 else ""

        if not name or name in seen:
            continue
        seen.add(name)

        cards.append({
            "id": bot_id,
            "name": name,
            "description": desc,
            "greeting": "",
            "avatar_url": avatar,
            "background_url": "",
            "connectors_count": 0,
            "followers_count": 0,
            "creator": "",
            "creator_id": None,
            "tags": [],
            "chat_url": f"{BASE_URL}{href.split('?')[0]}",
        })

    return cards


def scrape_all_tabs(
    output_dir: str = "talkie_tabs",
    tab_delay: float = 3.0,
) -> dict[str, list[dict]]:
    """Scrape all tabs. SSR only gives us the Featured tab directly."""
    import os

    os.makedirs(output_dir, exist_ok=True)
    session = _make_session()

    labels, featured_bots = scrape_for_you(session)

    all_results: dict[str, list[dict]] = {}
    total = len(labels)

    for idx, lab in enumerate(labels, 1):
        label_id = lab["labelId"]
        label_name = lab["labelName"]
        safe_name = re.sub(r"[^a-zA-Z0-9]+", "_", label_name).strip("_").lower()

        print(f"\n{'='*60}")
        print(f"[{idx}/{total}] Tab: {label_name} (id={label_id})")
        print(f"{'='*60}")

        if idx == 1 and featured_bots:
            bots = featured_bots
            print(f"[+] Using SSR data: {len(bots)} bots")
        else:
            bots = scrape_tab_api(label_id, session)
            if not bots:
                print("[*] API returned no bots, using SSR fallback ...")
                bots = scrape_tab_ssr(label_id, label_name, session)
            print(f"[+] Extracted {len(bots)} bots")

        all_results[label_name] = bots

        tag_file = os.path.join(output_dir, f"{safe_name}.json")
        with open(tag_file, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved {len(bots)} bots → {tag_file}")

        if idx < total:
            time.sleep(tab_delay)

    print(f"\n{'='*60}")
    print(f"All done! {total} tabs scraped:")
    for name, bots in all_results.items():
        g = sum(1 for b in bots if b.get("greeting"))
        print(f"  {name}: {len(bots)} bots ({g} with greeting)")
    print(f"{'='*60}")

    return all_results


def main():
    parser = argparse.ArgumentParser(description="Scrape Talkie AI bot cards")
    parser.add_argument(
        "--all-tabs", action="store_true",
        help="Scrape bot cards for ALL tabs",
    )
    parser.add_argument(
        "--tab", type=str, default=None,
        help="Scrape a specific tab by name (e.g. 'Anime & Game')",
    )
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Output path — directory for --all-tabs, file for single tab",
    )
    parser.add_argument(
        "--tab-delay", type=float, default=3.0,
        help="Delay between tab scrapes (default=3s)",
    )
    args = parser.parse_args()

    if args.all_tabs:
        output_dir = args.output or "talkie_tabs"
        scrape_all_tabs(output_dir=output_dir, tab_delay=args.tab_delay)
        return

    session = _make_session()
    labels, bots = scrape_for_you(session)

    if args.tab and args.tab != "Featured":
        tab_id = None
        for lab in labels:
            if lab["labelName"] == args.tab or lab["labelName"].lstrip("🌟 ") == args.tab:
                tab_id = lab["labelId"]
                break
        if tab_id is None:
            available = [l["labelName"] for l in labels]
            print(f"[!] Tab '{args.tab}' not found. Available: {available}", file=sys.stderr)
            sys.exit(1)

        print(f"[*] Fetching tab '{args.tab}' (id={tab_id}) ...")
        bots = scrape_tab_api(tab_id, session)
        if not bots:
            bots = scrape_tab_ssr(tab_id, args.tab, session)
        print(f"[+] Extracted {len(bots)} bots")

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(bots, f, ensure_ascii=False, indent=2)
        print(f"\n[+] Saved {len(bots)} bots to {args.output}")
    else:
        _print_bots_summary(bots)


def _print_bots_summary(bots: list[dict]):
    print(f"\n{'='*60}")
    print(f"Total: {len(bots)} bots")
    print(f"{'='*60}")
    for i, bot in enumerate(bots[:10], 1):
        print(f"\n--- Bot {i} ---")
        print(f"  Name:        {bot.get('name', 'N/A')}")
        print(f"  ID:          {bot.get('id', 'N/A')}")
        desc = bot.get("description", "")
        if desc:
            print(f"  Description: {desc[:80]}{'...' if len(desc) > 80 else ''}")
        greeting = bot.get("greeting", "")
        if greeting:
            print(f"  Greeting:    {greeting[:100]}{'...' if len(greeting) > 100 else ''}")
        print(f"  Connectors:  {bot.get('connectors_count', 0)}")
        print(f"  Creator:     {bot.get('creator', 'N/A')}")
        url = bot.get("chat_url", "")
        if url:
            print(f"  URL:         {url}")
    if len(bots) > 10:
        print(f"\n  ... and {len(bots) - 10} more bots")
    print()


if __name__ == "__main__":
    main()
