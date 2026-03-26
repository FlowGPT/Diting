"""
Joyland AI Bot Card Scraper

Scrapes bot cards from joyland.ai using Playwright (client-side rendered Vue SPA).
The site uses Akamai WAF on its API, so we render pages with a real browser
and extract card data from the DOM.

Usage:
  python scrape_joyland.py                           # "For You" category only
  python scrape_joyland.py --all-categories          # Scrape ALL categories
  python scrape_joyland.py --category anime          # Scrape one category
  python scrape_joyland.py --all-categories -o data/ # Per-category JSONs to data/
  python scrape_joyland.py --scroll-rounds 5         # Scroll 5 times for more cards
  python scrape_joyland.py --no-enrich               # Skip scenario/welcome_message
"""

import argparse
import json
import os
import re
import sys
import time

from playwright.sync_api import sync_playwright, Page, TimeoutError as PwTimeout

BASE_URL = "https://www.joyland.ai"

CATEGORY_MAP: dict[str, str] = {
    "for-you":           "For You",
    "anime":             "Anime",
    "romance":           "Romance",
    "oc":                "OC",
    "rpg":               "RPG",
    "furry":             "Furry",
    "game-characters":   "Game Characters",
    "bl-abo":            "BL & ABO",
    "movie-tv":          "Movie & TV",
    "helpers":           "Helpers",
    "vtuber":            "VTuber",
    "cartoon":           "Cartoon",
    "interactive-story": "Interactive story",
    "ai-roleplay":       "Ai-Roleplay",
}


def dismiss_login_dialog(page: Page) -> None:
    """Close the login/register popup if it appears."""
    try:
        close_btn = page.locator("div[role='dialog'] >> text=✕").first
        if close_btn.is_visible(timeout=3000):
            close_btn.click()
            page.wait_for_timeout(500)
            return
    except (PwTimeout, Exception):
        pass

    for sel in [
        "div[role='dialog'] button:has-text('✕')",
        "div[role='dialog'] [aria-label='Close']",
        "div[role='dialog'] .close-icon",
    ]:
        try:
            btn = page.locator(sel).first
            if btn.is_visible(timeout=1000):
                btn.click()
                page.wait_for_timeout(500)
                return
        except (PwTimeout, Exception):
            continue

    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
    except Exception:
        pass


def extract_cards(page: Page) -> list[dict]:
    """Extract all bot cards from the current page DOM."""
    return page.evaluate("""() => {
        const cards = [];
        const links = document.querySelectorAll('main a[href^="/chat/"], main a[href^="/adventure/"]');
        for (const link of links) {
            const href = link.getAttribute('href') || '';
            const chatMatch = href.match(/^\\/(chat|adventure)\\/([^/]+)/);
            if (!chatMatch) continue;

            const type = chatMatch[1];
            const slug = chatMatch[2];
            const botId = slug.split('-')[0];

            const img = link.querySelector('img');
            const avatar = img ? img.src : '';

            const nameEl = link.querySelector('div > div > div:first-child');
            const name = nameEl ? nameEl.textContent.trim() : '';

            const descEls = link.querySelectorAll('div > div > div');
            let description = '';
            for (const d of descEls) {
                const dt = d.textContent.trim();
                if (dt && dt !== name && !dt.match(/^[\\d.]+[km]?$/) && dt.length > 3) {
                    description = dt;
                    break;
                }
            }

            const statTexts = [];
            const walker = document.createTreeWalker(
                link, NodeFilter.SHOW_TEXT, null
            );
            let node;
            while (node = walker.nextNode()) {
                const t = node.textContent.trim();
                if (t.match(/^[\\d,.]+[km]?$/i) && t.length >= 2) {
                    statTexts.push(t);
                }
            }

            cards.push({
                id: botId,
                slug: slug,
                name: name,
                description: description,
                type: type,
                chat_url: 'https://www.joyland.ai' + href,
                avatar: avatar,
                chat_count: statTexts[0] || '',
                likes: statTexts[1] || '',
            });
        }

        const seen = new Set();
        return cards.filter(c => {
            if (seen.has(c.slug)) return false;
            seen.add(c.slug);
            return true;
        });
    }""")


def extract_chat_detail(page: Page, chat_url: str) -> dict:
    """Navigate to a chat page and extract scenario + welcome message."""
    try:
        page.goto(chat_url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(3000)
        dismiss_login_dialog(page)
        page.wait_for_timeout(1000)

        return page.evaluate("""() => {
            const result = {};

            // Scenario text (starts with "Scenario:")
            const allDivs = document.querySelectorAll('div');
            for (const div of allDivs) {
                const text = div.textContent?.trim();
                if (text && text.startsWith('Scenario:') && text.length > 50) {
                    const childDivs = div.querySelectorAll('div');
                    if (childDivs.length <= 1) {
                        result.scenario = text;
                        break;
                    }
                }
            }

            // Welcome message: first bot reply (div.robot-text > .markdown-body)
            const robotText = document.querySelector('.robot-text .markdown-body');
            if (robotText) {
                result.welcome_message = robotText.textContent?.trim() || '';
            }

            // Tags
            const tagLinks = document.querySelectorAll('a[href^="/search/"]');
            result.tags = Array.from(tagLinks).map(a => a.textContent?.trim()).filter(Boolean);

            // Author
            const authorLink = document.querySelector('a[href^="/profile/"]');
            if (authorLink) {
                result.author = authorLink.textContent?.trim();
            }

            return result;
        }""")
    except Exception as e:
        print(f"    [!] Failed to extract detail from {chat_url}: {e}", file=sys.stderr)
        return {}


def enrich_cards_with_details(
    page: Page,
    cards: list[dict],
    delay: float = 2.0,
) -> list[dict]:
    """Visit each bot's chat page to extract scenario + welcome message."""
    targets = [c for c in cards if c.get("chat_url")]
    if not targets:
        return cards

    total = len(targets)
    print(f"  Fetching details for {total} bots ...")

    for i, card in enumerate(targets, 1):
        detail = extract_chat_detail(page, card["chat_url"])
        if detail.get("scenario"):
            card["scenario"] = detail["scenario"]
        if detail.get("welcome_message"):
            card["welcome_message"] = detail["welcome_message"]
        if detail.get("tags"):
            card["tags"] = detail["tags"]
        if detail.get("author"):
            card["author"] = detail["author"]

        if i % 10 == 0 or i == total:
            print(f"    [{i}/{total}] details fetched")
        time.sleep(delay)

    got = sum(1 for c in cards if c.get("welcome_message"))
    print(f"  Welcome messages: {got}/{total}")
    return cards


def scroll_for_more(page: Page, rounds: int = 3, pause: float = 2.0) -> None:
    """Scroll down to trigger infinite loading."""
    for i in range(rounds):
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(int(pause * 1000))
        prev_height = page.evaluate("document.body.scrollHeight")
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(int(pause * 1000))
        new_height = page.evaluate("document.body.scrollHeight")
        if new_height == prev_height:
            break


def scrape_category(
    page: Page,
    category_slug: str,
    scroll_rounds: int = 3,
    retries: int = 2,
    enrich: bool = True,
    detail_delay: float = 2.0,
) -> list[dict]:
    """Navigate to a category page and scrape all bot cards."""
    url = f"{BASE_URL}/category/{category_slug}"

    for attempt in range(retries + 1):
        try:
            print(f"  Navigating to {url} ...")
            page.goto(url, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(3000)

            dismiss_login_dialog(page)
            page.wait_for_timeout(2000)

            cards = extract_cards(page)
            if not cards and attempt < retries:
                print(f"  No cards found, waiting longer ...")
                page.wait_for_timeout(5000)
                cards = extract_cards(page)

            if not cards and attempt < retries:
                print(f"  Retrying ({attempt + 1}/{retries}) ...")
                continue

            if scroll_rounds > 0 and cards:
                print(f"  Scrolling ({scroll_rounds} rounds) ...")
                scroll_for_more(page, rounds=scroll_rounds)
                cards = extract_cards(page)

            print(f"  Extracted {len(cards)} cards from '{CATEGORY_MAP.get(category_slug, category_slug)}'")

            if enrich and cards:
                cards = enrich_cards_with_details(page, cards, delay=detail_delay)

            return cards

        except PwTimeout as e:
            if attempt < retries:
                print(f"  Timeout, retrying ({attempt + 1}/{retries}) ...")
                continue
            raise

    return []


def scrape_all_categories(
    page: Page,
    output_dir: str = "joyland_categories",
    scroll_rounds: int = 3,
    category_delay: float = 3.0,
    enrich: bool = True,
    detail_delay: float = 2.0,
) -> dict[str, list[dict]]:
    """Scrape all categories and save each to a separate JSON file."""
    os.makedirs(output_dir, exist_ok=True)
    all_data: dict[str, list[dict]] = {}

    for slug, display_name in CATEGORY_MAP.items():
        print(f"\n[{display_name}] ({slug})")
        try:
            cards = scrape_category(page, slug, scroll_rounds=scroll_rounds,
                                    enrich=enrich, detail_delay=detail_delay)
            all_data[slug] = cards

            out_path = os.path.join(output_dir, f"{slug}.json")
            with open(out_path, "w", encoding="utf-8") as f:
                json.dump(cards, f, ensure_ascii=False, indent=2)
            print(f"  Saved {len(cards)} cards to {out_path}")

        except Exception as e:
            print(f"  ERROR scraping '{display_name}': {e}", file=sys.stderr)
            all_data[slug] = []

        if category_delay > 0:
            time.sleep(category_delay)

    return all_data


def main():
    parser = argparse.ArgumentParser(description="Scrape Joyland AI bot cards")
    parser.add_argument("--category", "-c", default="for-you",
                        help="Category slug to scrape (default: for-you)")
    parser.add_argument("--all-categories", action="store_true",
                        help="Scrape all categories")
    parser.add_argument("--output", "-o", default="",
                        help="Output file or directory")
    parser.add_argument("--scroll-rounds", type=int, default=3,
                        help="Number of scroll rounds for infinite loading (default: 3)")
    parser.add_argument("--category-delay", type=float, default=3.0,
                        help="Delay between categories in seconds (default: 3)")
    parser.add_argument("--no-enrich", dest="enrich", action="store_false", default=True,
                        help="Skip fetching scenario/welcome_message from chat pages")
    parser.add_argument("--detail-delay", type=float, default=2.0,
                        help="Delay between chat page fetches in seconds (default: 2)")
    parser.add_argument("--headless", action="store_true", default=True,
                        help="Run browser in headless mode (default)")
    parser.add_argument("--no-headless", dest="headless", action="store_false",
                        help="Show browser window")
    args = parser.parse_args()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=args.headless)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1440, "height": 900},
            locale="en-US",
        )
        page = context.new_page()

        if args.all_categories:
            out_dir = args.output or "joyland_categories"
            data = scrape_all_categories(
                page,
                output_dir=out_dir,
                scroll_rounds=args.scroll_rounds,
                category_delay=args.category_delay,
                enrich=args.enrich,
                detail_delay=args.detail_delay,
            )
            total = sum(len(v) for v in data.values())
            print(f"\nDone. {total} total cards across {len(data)} categories.")

        else:
            slug = args.category
            if slug not in CATEGORY_MAP:
                print(f"Unknown category '{slug}'. Available: {', '.join(CATEGORY_MAP.keys())}")
                sys.exit(1)

            print(f"Scraping category: {CATEGORY_MAP[slug]}")
            cards = scrape_category(page, slug, scroll_rounds=args.scroll_rounds,
                                    enrich=args.enrich, detail_delay=args.detail_delay)

            out_file = args.output or f"joyland_{slug}.json"
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump(cards, f, ensure_ascii=False, indent=2)
            print(f"Saved {len(cards)} cards to {out_file}")

        browser.close()


if __name__ == "__main__":
    main()
