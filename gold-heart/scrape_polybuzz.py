"""
PolyBuzz Bot Card Scraper

Scrapes bot cards from polybuzz.ai using the REST API or Playwright browser.
Supports scraping individual tags or all tags at once.
Each tag's results are saved as a separate JSON file under the output directory.

Usage:
  python scrape_polybuzz.py --cuid <CUID>                        # Recommend tag
  python scrape_polybuzz.py --cuid <CUID> --all-tags             # ALL tags
  python scrape_polybuzz.py --cuid <CUID> --tag Anime            # One tag
  python scrape_polybuzz.py --cuid <CUID> --all-tags -o data/    # Save to data/
  python scrape_polybuzz.py --cuid <CUID> --no-greeting          # Skip greetings
  python scrape_polybuzz.py --browser                            # Playwright mode
"""

import argparse
import json
import math
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin

BASE_URL = "https://www.polybuzz.ai"
DISCOVER_URL = f"{BASE_URL}/discover"
API_BASE = "https://api.polybuzz.ai"
API_REC_LIST = f"{API_BASE}/api/scene/getRecListBuzz"
API_GET_CUID = f"{API_BASE}/api/user/getcuid"

TAG_MAP = {
    "Recommend": -1, "Webtoon": -3, "Anime": 7, "Dominant": 22,
    "OC": 6, "Mafia": 14, "Yandere": 26, "Furry": 89,
    "Femboy": 34, "Horror": 39, "Celebrity": 11, "Harem": 40,
    "Fantasy": 9, "Secret Crush": 19, "Game": 38, "Movies&TV": 10,
    "Text Game": 46, "RPG": 37, "Werewolf": 45, "Betray&Revenge": 67,
    "Adventure": 36, "Paranormal": 42, "Sci-Fi": 35, "BL": 48, "GL": 49,
}

GENDER_MAP = {"all": 0, "male": 1, "female": 2, "non-binary": 3}

CUID_COOKIE_NAME = "poly_cuid"


# ---------------------------------------------------------------------------
# Session / cuid helpers
# ---------------------------------------------------------------------------

def _make_session():
    import requests

    session = requests.Session()
    session.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Origin": BASE_URL,
        "Referer": f"{BASE_URL}/",
    })
    return session


def _obtain_cuid_via_api(session=None) -> str:
    """Try to get a cuid from the server API. May fail due to IP restrictions."""
    import requests

    sess = session or _make_session()
    key = f"{int(time.time() * 1000)}_{math.floor(random.random() * 10000)}"
    try:
        resp = sess.get(
            API_GET_CUID,
            params={"_key": key, "localLanguage": "en-US", "localTimezone": "UTC", "cuid": ""},
            timeout=15,
        )
        data = resp.json()
        if data.get("errNo") == 0 and data.get("data", {}).get("cuid"):
            return data["data"]["cuid"]
    except Exception as e:
        print(f"[!] API getcuid failed: {e}", file=sys.stderr)
    return ""


def _obtain_cuid_via_browser() -> str:
    """Launch a headless browser, visit the site, and extract the cuid cookie."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[!] Playwright not installed, cannot obtain cuid via browser", file=sys.stderr)
        return ""

    print("[*] Obtaining cuid via headless browser ...")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="en-US",
        )
        page = context.new_page()
        page.goto(BASE_URL, wait_until="networkidle", timeout=60000)
        time.sleep(2)

        for cookie in context.cookies():
            if cookie["name"] == CUID_COOKIE_NAME:
                cuid = cookie["value"]
                print(f"[+] Got cuid from browser: {cuid[:40]}...")
                browser.close()
                return cuid

        browser.close()
    print("[!] Could not find cuid cookie in browser", file=sys.stderr)
    return ""


def obtain_cuid(session=None) -> str:
    """Get a valid cuid: API first, then Playwright fallback."""
    cuid = _obtain_cuid_via_api(session)
    if cuid:
        print(f"[+] Got cuid from API: {cuid[:40]}...")
        return cuid
    print("[*] API cuid failed, trying browser fallback ...")
    return _obtain_cuid_via_browser()


# ---------------------------------------------------------------------------
# API-based scraping (primary strategy)
# ---------------------------------------------------------------------------

def scrape_api(
    tag: str = "Recommend",
    gender: str = "all",
    cuid: str = "",
    page_size: int = 30,
    session=None,
) -> list[dict]:
    """Fetch bot cards from the PolyBuzz REST API (requires valid cuid header)."""
    import requests

    sess = session or _make_session()
    tag_id = TAG_MAP.get(tag, -1)
    gender_id = GENDER_MAP.get(gender, 0)

    print(f"[*] API scraping tag '{tag}' (tagId={tag_id}) ...")
    resp = sess.get(
        API_REC_LIST,
        params={
            "tagId": str(tag_id),
            "filterGender": str(gender_id),
            "pageNo": "1",
            "pageSize": str(page_size),
        },
        headers={"cuid": cuid},
        timeout=20,
    )
    resp.raise_for_status()
    data = resp.json()

    if data.get("errNo") != 0:
        print(f"[!] API error: {data.get('errMsg')}", file=sys.stderr)
        return []

    scenes = data.get("data", {}).get("list", [])
    cards = [normalize_card(s) for s in scenes]
    print(f"[+] Got {len(cards)} bot cards from API")
    return cards


# ---------------------------------------------------------------------------
# Card normalisation
# ---------------------------------------------------------------------------

def normalize_card(scene: dict) -> dict:
    tags = []
    for t in (scene.get("sceneTags") or []):
        if isinstance(t, dict):
            tags.append(t.get("tagName", ""))
        elif isinstance(t, str):
            tags.append(t)

    chat_cnt = scene.get("totalChatCnt", 0)
    if isinstance(chat_cnt, str):
        chat_cnt = int(chat_cnt) if chat_cnt.isdigit() else 0

    scene_id = scene.get("secretSceneId", "") or scene.get("sceneCode", "")

    return {
        "id": scene_id,
        "name": scene.get("sceneName", ""),
        "brief": scene.get("brief", "") or scene.get("sceneBrief", ""),
        "tags": tags,
        "total_chat_count": chat_cnt,
        "avatar_url": scene.get("chatbotAvatarUrl", ""),
        "background_url": scene.get("chatBackgroundImgUrl", ""),
        "creator": scene.get("createUserName", ""),
        "chat_url": build_chat_url(scene),
    }


def build_chat_url(scene: dict) -> str:
    code = scene.get("secretSceneId", "") or scene.get("sceneCode", "")
    name = scene.get("sceneName", "")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    if code and slug:
        return f"{BASE_URL}/character/chat/{slug}-{code}"
    return ""


# ---------------------------------------------------------------------------
# Greeting / welcome message fetching
# ---------------------------------------------------------------------------

def fetch_greeting(chat_url: str, session=None, cuid: str = "", max_retries: int = 3) -> dict:
    """
    Fetch a bot's chat page and extract the welcome message (speechText)
    from the Nuxt SSR payload. Requires the poly_cuid cookie to be set.
    Returns a dict with 'greeting' and optionally 'creator'.
    """
    import requests

    if not chat_url:
        return {}

    sess = session or _make_session()
    if cuid:
        sess.cookies.set(CUID_COOKIE_NAME, cuid, domain=".polybuzz.ai")

    html_headers = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}

    for attempt in range(max_retries + 1):
        try:
            resp = sess.get(chat_url, headers=html_headers, timeout=20)
            resp.raise_for_status()
        except Exception as e:
            print(f"  [!] Failed to fetch {chat_url}: {e}", file=sys.stderr)
            return {}

        html = resp.text
        match = re.search(
            r'<script\s+type="application/json"\s*[^>]*>(.*?)</script>',
            html, re.DOTALL,
        )
        if not match:
            return _parse_greeting_from_html(html)

        try:
            raw = json.loads(match.group(1))
        except json.JSONDecodeError:
            return _parse_greeting_from_html(html)

        def resolve_simple(idx, depth=0):
            if depth > 5 or not isinstance(idx, int) or idx < 0 or idx >= len(raw):
                return idx
            val = raw[idx]
            if isinstance(val, list) and len(val) == 2 and val[0] in (
                "ShallowReactive", "ShallowRef", "Reactive",
            ):
                return resolve_simple(val[1], depth + 1)
            return val

        for i, item in enumerate(raw):
            if isinstance(item, dict) and "speechText" in item and "sceneName" in item:
                result = {}
                speech = resolve_simple(item["speechText"])
                if isinstance(speech, str) and speech:
                    result["greeting"] = speech
                creator = resolve_simple(item.get("createUserName"))
                if isinstance(creator, str) and creator:
                    result["creator"] = creator
                return result

        rate_limited = False
        for item in raw:
            if isinstance(item, dict):
                err_idx = item.get("errNo") or item.get("errMsg")
                err_val = resolve_simple(err_idx) if err_idx is not None else None
                if err_val == 598 or (isinstance(err_val, str) and "captcha" in err_val.lower()):
                    rate_limited = True
                    break

        if rate_limited and attempt < max_retries:
            wait = (attempt + 1) * 5
            print(f"  [!] Rate limited, retrying in {wait}s ...", file=sys.stderr)
            time.sleep(wait)
            continue

        if rate_limited:
            return _parse_greeting_from_html(html)

        break

    return {}


def _parse_greeting_from_html(html: str) -> dict:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    for p_tag in soup.select("p"):
        text = p_tag.get_text(strip=True)
        if len(text) > 20 and not text.startswith("All responses"):
            parent_text = p_tag.parent.get_text(strip=True) if p_tag.parent else ""
            if "AI-generated" not in parent_text:
                return {"greeting": text}
    return {}


def enrich_with_greetings(
    cards: list[dict],
    concurrency: int = 3,
    session=None,
    cuid: str = "",
) -> list[dict]:
    targets = [(i, c) for i, c in enumerate(cards) if c.get("chat_url")]
    if not targets:
        return cards

    total = len(targets)
    sess = session or _make_session()
    if cuid:
        sess.cookies.set(CUID_COOKIE_NAME, cuid, domain=".polybuzz.ai")

    if concurrency <= 1:
        print(f"[*] Fetching welcome messages for {total} bots (sequential) ...")
        for done, (idx, card) in enumerate(targets, 1):
            info = fetch_greeting(card["chat_url"], session=sess, cuid=cuid)
            if info.get("greeting"):
                cards[idx]["greeting"] = info["greeting"]
            if info.get("creator") and not cards[idx].get("creator"):
                cards[idx]["creator"] = info["creator"]
            if done % 10 == 0 or done == total:
                print(f"  [{done}/{total}] welcome messages fetched")
            time.sleep(1.5)
    else:
        print(f"[*] Fetching welcome messages for {total} bots (concurrency={concurrency}) ...")
        done = 0

        def _fetch(idx_card):
            idx, card = idx_card
            time.sleep(0.5)
            info = fetch_greeting(card["chat_url"], session=sess, cuid=cuid)
            return idx, info

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures = {pool.submit(_fetch, t): t for t in targets}
            for future in as_completed(futures):
                idx, info = future.result()
                if info.get("greeting"):
                    cards[idx]["greeting"] = info["greeting"]
                if info.get("creator") and not cards[idx].get("creator"):
                    cards[idx]["creator"] = info["creator"]
                done += 1
                if done % 10 == 0 or done == total:
                    print(f"  [{done}/{total}] welcome messages fetched")

    got = sum(1 for c in cards if c.get("greeting"))
    print(f"[+] Welcome messages: {got}/{total} successfully fetched")
    return cards


# ---------------------------------------------------------------------------
# HTML link fallback (rarely needed now)
# ---------------------------------------------------------------------------

def parse_html_links(html: str) -> list[dict]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    cards = []
    seen = set()

    for link in soup.select('a[href*="/character/chat/"]'):
        href = link.get("href", "")
        m = re.search(r"/character/chat/[\w-]+-([A-Za-z0-9]{4,6})", href)
        scene_id = m.group(1) if m else ""

        img = link.select_one("img")
        avatar = img.get("src", "") if img else ""

        texts = [el.get_text(strip=True) for el in link.select("div, span, p")]
        texts = [t for t in texts if t]

        name = ""
        chat_count_str = ""
        brief = ""
        count_pat = re.compile(r"^[\d.]+[KMB]?$", re.I)

        for t in texts:
            if count_pat.match(t) and not chat_count_str:
                chat_count_str = t
            elif not name and 1 < len(t) < 80 and not count_pat.match(t):
                name = t
            elif name and not brief and len(t) > len(name) and len(t) > 10:
                brief = t

        if not name or name in seen:
            continue
        seen.add(name)

        clean_href = href.split("?")[0]
        cards.append({
            "id": scene_id,
            "name": name,
            "brief": brief,
            "tags": [],
            "total_chat_count_str": chat_count_str,
            "avatar_url": avatar,
            "chat_url": urljoin(BASE_URL, clean_href) if not clean_href.startswith("http") else clean_href,
        })

    return cards


# ---------------------------------------------------------------------------
# Strategy 1: API (primary) with HTML fallback
# ---------------------------------------------------------------------------

def scrape_ssr(
    tag: str = "Recommend",
    gender: str = "all",
    fetch_greetings: bool = True,
    concurrency: int = 3,
    session=None,
    cuid: str = "",
) -> list[dict]:
    sess = session or _make_session()

    if cuid:
        cards = scrape_api(tag=tag, gender=gender, cuid=cuid, session=sess)
    else:
        cards = []

    if not cards:
        tag_id = TAG_MAP.get(tag, -1)
        url = BASE_URL if tag_id == -1 else f"{BASE_URL}/?businessId={tag_id}"
        print(f"[*] Falling back to HTML parsing for tag '{tag}' ...")
        try:
            resp = sess.get(url, timeout=30)
            resp.raise_for_status()
            cards = parse_html_links(resp.text)
            print(f"[+] Extracted {len(cards)} bot cards from HTML links")
        except Exception as e:
            print(f"[!] HTML fallback failed: {e}", file=sys.stderr)

    if fetch_greetings and cards:
        cards = enrich_with_greetings(cards, concurrency=concurrency, session=sess, cuid=cuid)

    return cards


def scrape_all_tags(
    fetch_greetings: bool = True,
    concurrency: int = 3,
    output_dir: str = "tags",
    tag_delay: float = 5.0,
    cuid: str = "",
) -> dict[str, list[dict]]:
    """Scrape bot cards for every tag. Returns {tag_name: [cards]}."""
    import os

    os.makedirs(output_dir, exist_ok=True)
    session = _make_session()

    if not cuid:
        cuid = obtain_cuid(session)
    if not cuid:
        print("[!] Could not obtain cuid. API scraping will be skipped.", file=sys.stderr)

    all_results: dict[str, list[dict]] = {}
    tag_names = list(TAG_MAP.keys())
    total = len(tag_names)

    for idx, tag in enumerate(tag_names, 1):
        print(f"\n{'='*60}")
        print(f"[{idx}/{total}] Tag: {tag}")
        print(f"{'='*60}")

        try:
            cards = scrape_ssr(
                tag=tag,
                fetch_greetings=fetch_greetings,
                concurrency=concurrency,
                session=session,
                cuid=cuid,
            )
        except Exception as e:
            print(f"[!] Error scraping tag '{tag}': {e}", file=sys.stderr)
            cards = []

        all_results[tag] = cards

        safe_name = re.sub(r"[^a-zA-Z0-9]+", "_", tag).strip("_").lower()
        tag_file = os.path.join(output_dir, f"{safe_name}.json")
        with open(tag_file, "w", encoding="utf-8") as f:
            json.dump(cards, f, ensure_ascii=False, indent=2)
        print(f"[+] Saved {len(cards)} cards → {tag_file}")

        if idx < total:
            print(f"[*] Waiting {tag_delay}s before next tag ...")
            time.sleep(tag_delay)

    print(f"\n{'='*60}")
    print(f"All done! {total} tags scraped:")
    for tag, cards in all_results.items():
        g = sum(1 for c in cards if c.get("greeting"))
        print(f"  {tag}: {len(cards)} cards ({g} with greeting)")
    print(f"{'='*60}")

    return all_results


# ---------------------------------------------------------------------------
# Strategy 2: Browser (Playwright)
# ---------------------------------------------------------------------------

def scrape_browser(
    pages: int = 1,
    tag: str = "Recommend",
    gender: str = "all",
    headless: bool = True,
    fetch_greetings: bool = True,
    concurrency: int = 5,
) -> list[dict]:
    from playwright.sync_api import sync_playwright

    all_cards: list[dict] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
            locale="en-US",
        )
        page = context.new_page()

        url = DISCOVER_URL
        print(f"[*] Browser scraping {url} ...")
        page.goto(url, wait_until="networkidle", timeout=60000)
        time.sleep(2)

        if tag != "Recommend" and tag in TAG_MAP:
            try:
                page.click(f'text="{tag}"', timeout=5000)
                time.sleep(2)
            except Exception:
                print(f"[!] Could not click tag '{tag}'", file=sys.stderr)

        cards = extract_cards_from_dom(page)
        all_cards.extend(cards)
        print(f"[+] Page 1: {len(cards)} cards")

        for pg in range(2, pages + 1):
            scroll_container = page.query_selector(".polyai-main-wrap")
            if scroll_container:
                scroll_container.evaluate("el => el.scrollTop = el.scrollHeight")
            else:
                page.evaluate("window.scrollTo(0, document.body.scrollHeight)")

            time.sleep(3)
            dismiss_login_dialog(page)

            new_cards = extract_cards_from_dom(page)
            fresh = [c for c in new_cards if c["name"] not in {x["name"] for x in all_cards}]
            all_cards.extend(fresh)
            print(f"[+] Page {pg}: {len(fresh)} new cards (total: {len(all_cards)})")

            if not fresh:
                print("[*] No new cards loaded, stopping.")
                break

        browser.close()

    if fetch_greetings and all_cards:
        all_cards = enrich_with_greetings(all_cards, concurrency=concurrency)

    return all_cards


def dismiss_login_dialog(page):
    try:
        close_btn = page.query_selector('button:has-text("×"), [aria-label="Close"]')
        if close_btn:
            close_btn.click()
            time.sleep(0.5)
            return
        page.keyboard.press("Escape")
        time.sleep(0.5)
    except Exception:
        pass


def extract_cards_from_dom(page) -> list[dict]:
    return page.evaluate("""() => {
        const cards = [];
        const links = document.querySelectorAll('a[href*="/character/chat/"]');
        for (const link of links) {
            const href = link.getAttribute('href') || '';
            const imgEl = link.querySelector('img');
            const avatarUrl = imgEl ? imgEl.src : '';

            const textEls = link.querySelectorAll('div, span, p');
            let name = '', brief = '', chatCount = '';
            const allText = [];
            for (const el of textEls) {
                const t = el.textContent?.trim();
                if (t) allText.push({text: t, el: el});
            }

            const countPattern = /^[\\d.]+[KMB]?$/i;
            for (const {text} of allText) {
                if (countPattern.test(text) && !chatCount) {
                    chatCount = text;
                } else if (!name && text.length > 0 && text.length < 80 && !countPattern.test(text)) {
                    if (!name) name = text;
                }
            }

            const match = href.match(/\\/character\\/chat\\/[\\w-]+-([A-Za-z0-9]+)/);
            const sceneCode = match ? match[1] : '';

            cards.push({
                id: sceneCode,
                name: name,
                brief: brief,
                tags: [],
                total_chat_count_str: chatCount,
                avatar_url: avatarUrl,
                chat_url: href.startsWith('http') ? href : 'https://www.polybuzz.ai' + href,
            });
        }

        const seen = new Set();
        return cards.filter(c => {
            if (!c.name || seen.has(c.name)) return false;
            seen.add(c.name);
            return true;
        });
    }""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Scrape PolyBuzz bot cards")
    parser.add_argument(
        "--all-tags", action="store_true",
        help="Scrape bot cards for ALL tags (saves each tag as a separate JSON)",
    )
    parser.add_argument(
        "--tag", type=str, default="Recommend",
        help=f"Tag filter (single tag mode). Options: {', '.join(TAG_MAP.keys())}",
    )
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Output path — directory for --all-tags, file for single tag",
    )
    parser.add_argument(
        "--no-greeting", action="store_true",
        help="Skip fetching greeting/opening message from each bot's chat page",
    )
    parser.add_argument(
        "--concurrency", type=int, default=3,
        help="Number of concurrent requests for greeting fetching (default=3)",
    )
    parser.add_argument(
        "--tag-delay", type=float, default=5.0,
        help="Delay in seconds between tag scrapes to avoid rate-limiting (default=5)",
    )
    parser.add_argument(
        "--browser", action="store_true",
        help="Use Playwright browser instead of API (single tag only)",
    )
    parser.add_argument(
        "--pages", type=int, default=1,
        help="Number of pages to load (browser mode only, default=1)",
    )
    parser.add_argument(
        "--no-headless", action="store_true",
        help="Show browser window (browser mode only)",
    )
    parser.add_argument(
        "--cuid", type=str, default="",
        help="Provide a cuid manually (from browser cookie 'poly_cuid')",
    )
    args = parser.parse_args()

    cuid = args.cuid

    if args.all_tags:
        output_dir = args.output or "tags"
        scrape_all_tags(
            fetch_greetings=not args.no_greeting,
            concurrency=args.concurrency,
            output_dir=output_dir,
            tag_delay=args.tag_delay,
            cuid=cuid,
        )
        return

    if args.browser:
        cards = scrape_browser(
            pages=args.pages,
            tag=args.tag,
            headless=not args.no_headless,
            fetch_greetings=not args.no_greeting,
            concurrency=args.concurrency,
        )
    else:
        session = _make_session()
        if not cuid:
            cuid = obtain_cuid(session)
        if not cuid:
            print(
                "[!] Could not obtain cuid. Either:\n"
                "    1. Provide --cuid <VALUE> (from browser cookie 'poly_cuid')\n"
                "    2. Install Playwright: pip install playwright && playwright install chromium\n"
                "    3. Use --browser mode",
                file=sys.stderr,
            )
            sys.exit(1)
        cards = scrape_ssr(
            tag=args.tag,
            fetch_greetings=not args.no_greeting,
            concurrency=args.concurrency,
            session=session,
            cuid=cuid,
        )

    if args.output:
        result = json.dumps(cards, ensure_ascii=False, indent=2)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(result)
        print(f"\n[+] Saved {len(cards)} cards to {args.output}")
    else:
        _print_cards_summary(cards)


def _print_cards_summary(cards: list[dict]):
    print(f"\n{'='*60}")
    print(f"Total: {len(cards)} bot cards")
    print(f"{'='*60}")
    for i, card in enumerate(cards[:10], 1):
        print(f"\n--- Card {i} ---")
        print(f"  Name:  {card.get('name', 'N/A')}")
        print(f"  ID:    {card.get('id', 'N/A')}")
        brief = card.get("brief", "")
        if brief:
            print(f"  Brief: {brief[:80]}{'...' if len(brief) > 80 else ''}")
        tags = card.get("tags", [])
        if tags:
            print(f"  Tags:  {', '.join(tags)}")
        cnt = card.get("total_chat_count") or card.get("total_chat_count_str", "")
        if cnt:
            print(f"  Chats: {cnt}")
        greeting = card.get("greeting", "")
        if greeting:
            print(f"  Greeting: {greeting[:100]}{'...' if len(greeting) > 100 else ''}")
        url = card.get("chat_url", "")
        if url:
            print(f"  URL:   {url}")
    if len(cards) > 10:
        print(f"\n  ... and {len(cards) - 10} more cards")
    print()


if __name__ == "__main__":
    main()
