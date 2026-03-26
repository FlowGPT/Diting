"""
Website Info Scraper

Extracts product positioning and website introduction from any given URL.
Pulls metadata (title, description, OG tags, JSON-LD), headings, and
key paragraphs to build a concise profile of the site.

Usage:
  python website_short/scrape_website_info.py https://nomi.ai/
  python website_short/scrape_website_info.py https://example.com -o output.json
  python website_short/scrape_website_info.py https://a.com https://b.com -o results.json
"""

import argparse
import json
import re
import sys
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, Comment

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

NOISY_TAGS = {
    "script", "style", "noscript", "iframe", "svg", "img",
    "video", "audio", "canvas", "map", "figure", "picture",
    "nav", "footer", "header",
}


def _session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7",
    })
    return s


def fetch_html(url: str, session: requests.Session | None = None) -> str:
    sess = session or _session()
    resp = sess.get(url, timeout=20, allow_redirects=True)
    resp.raise_for_status()
    resp.encoding = resp.apparent_encoding or "utf-8"
    return resp.text


def _text(tag) -> str:
    if tag is None:
        return ""
    t = tag.get_text(separator=" ", strip=True) if hasattr(tag, "get_text") else str(tag)
    return re.sub(r"\s+", " ", t).strip()


def _meta(soup: BeautifulSoup, name: str) -> str:
    tag = soup.find("meta", attrs={"name": name}) or soup.find("meta", attrs={"property": name})
    if tag and tag.get("content"):
        return tag["content"].strip()
    return ""


def extract_jsonld(soup: BeautifulSoup) -> list[dict]:
    results = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string)
            if isinstance(data, list):
                results.extend(data)
            else:
                results.append(data)
        except (json.JSONDecodeError, TypeError):
            pass
    return results


def extract_headings(soup: BeautifulSoup, levels: tuple = ("h1", "h2", "h3")) -> list[dict]:
    seen = set()
    headings = []
    for tag in soup.find_all(levels):
        text = _text(tag)
        if text and text not in seen and len(text) > 2:
            seen.add(text)
            headings.append({"level": tag.name, "text": text})
    return headings


def extract_key_paragraphs(soup: BeautifulSoup, max_count: int = 15, min_len: int = 30) -> list[str]:
    """Extract meaningful paragraphs from the page body."""
    for tag in soup.find_all(NOISY_TAGS):
        tag.decompose()
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()

    paragraphs = []
    seen = set()
    for tag in soup.find_all(["p", "li", "span", "div"]):
        if tag.find(["p", "li", "div"]):
            continue
        text = _text(tag)
        if len(text) < min_len:
            continue
        key = text[:80].lower()
        if key in seen:
            continue
        seen.add(key)
        paragraphs.append(text)
        if len(paragraphs) >= max_count:
            break
    return paragraphs


def extract_features(headings: list[dict], paragraphs: list[str]) -> list[str]:
    """Pull out short feature/benefit phrases from headings and paragraphs."""
    features = []
    for h in headings:
        if h["level"] in ("h2", "h3") and len(h["text"]) < 120:
            features.append(h["text"])
    for p in paragraphs:
        if len(p) < 150 and any(kw in p.lower() for kw in [
            "feature", "benefit", "create", "build", "customiz", "privacy",
            "free", "unlimited", "memory", "voice", "chat", "roleplay",
            "companion", "friend", "partner", "ai ", "generate",
        ]):
            if p not in features:
                features.append(p)
    return features[:20]


def scrape_website_info(url: str, session: requests.Session | None = None) -> dict:
    """Main entry: fetch a URL and return structured website info."""
    parsed = urlparse(url)
    domain = parsed.netloc or parsed.path

    html = fetch_html(url, session)
    soup = BeautifulSoup(html, "lxml")

    title = _text(soup.title) if soup.title else ""
    description = _meta(soup, "description") or _meta(soup, "og:description")
    og_title = _meta(soup, "og:title")
    og_image = _meta(soup, "og:image")
    keywords = _meta(soup, "keywords")
    og_site_name = _meta(soup, "og:site_name")

    jsonld = extract_jsonld(soup)
    jsonld_description = ""
    jsonld_name = ""
    for item in jsonld:
        if isinstance(item, dict):
            if not jsonld_description and item.get("description"):
                jsonld_description = item["description"]
            if not jsonld_name and item.get("name"):
                jsonld_name = item["name"]

    headings = extract_headings(soup)
    soup_copy = BeautifulSoup(html, "lxml")
    paragraphs = extract_key_paragraphs(soup_copy)
    features = extract_features(headings, paragraphs)

    product_name = og_site_name or jsonld_name or og_title or title
    intro = description or jsonld_description
    h1_text = next((h["text"] for h in headings if h["level"] == "h1"), "")

    return {
        "url": url,
        "domain": domain,
        "product_name": product_name,
        "tagline": h1_text if h1_text != product_name else "",
        "title": title,
        "description": intro,
        "og_title": og_title,
        "og_image": og_image,
        "keywords": keywords,
        "headings": headings,
        "key_paragraphs": paragraphs,
        "features": features,
        "jsonld": jsonld,
    }


def print_report(info: dict):
    """Pretty-print the extracted website info."""
    w = 60
    print(f"\n{'=' * w}")
    print(f"  Website Analysis: {info['domain']}")
    print(f"{'=' * w}")

    print(f"\n📌 Product Name:  {info['product_name']}")
    if info["tagline"]:
        print(f"📝 Tagline:       {info['tagline']}")
    print(f"🔗 URL:           {info['url']}")

    print(f"\n{'─' * w}")
    print("  Product Positioning & Introduction")
    print(f"{'─' * w}")

    if info["description"]:
        print(f"\n  {info['description']}")

    if info["keywords"]:
        print(f"\n🏷️  Keywords: {info['keywords']}")

    if info["features"]:
        print(f"\n{'─' * w}")
        print("  Key Features & Highlights")
        print(f"{'─' * w}")
        for i, f in enumerate(info["features"], 1):
            print(f"  {i:2d}. {f}")

    if info["headings"]:
        print(f"\n{'─' * w}")
        print("  Page Structure (Headings)")
        print(f"{'─' * w}")
        for h in info["headings"]:
            indent = {"h1": "  ", "h2": "    ", "h3": "      "}.get(h["level"], "  ")
            print(f"{indent}[{h['level'].upper()}] {h['text']}")

    if info["key_paragraphs"]:
        print(f"\n{'─' * w}")
        print("  Key Content Excerpts")
        print(f"{'─' * w}")
        for i, p in enumerate(info["key_paragraphs"], 1):
            display = p if len(p) <= 200 else p[:200] + "..."
            print(f"  {i:2d}. {display}")

    if info["jsonld"]:
        print(f"\n{'─' * w}")
        print("  Structured Data (JSON-LD)")
        print(f"{'─' * w}")
        for item in info["jsonld"]:
            if isinstance(item, dict):
                t = item.get("@type", "Unknown")
                n = item.get("name", "")
                d = item.get("description", "")
                print(f"  Type: {t}")
                if n:
                    print(f"  Name: {n}")
                if d:
                    print(f"  Desc: {d[:150]}{'...' if len(d) > 150 else ''}")
                print()

    print(f"{'=' * w}\n")


def main():
    parser = argparse.ArgumentParser(
        description="Scrape website product positioning & introduction",
    )
    parser.add_argument("urls", nargs="+", help="One or more website URLs to analyze")
    parser.add_argument("-o", "--output", type=str, default=None,
                        help="Save results as JSON to this file")
    parser.add_argument("-q", "--quiet", action="store_true",
                        help="Only output JSON, no console report")
    args = parser.parse_args()

    session = _session()
    results = []

    for url in args.urls:
        if not url.startswith("http"):
            url = "https://" + url
        print(f"[*] Fetching {url} ...", file=sys.stderr)
        try:
            info = scrape_website_info(url, session)
            results.append(info)
            if not args.quiet:
                print_report(info)
        except Exception as e:
            print(f"[!] Failed to scrape {url}: {e}", file=sys.stderr)
            results.append({"url": url, "error": str(e)})

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(results if len(results) > 1 else results[0],
                      f, ensure_ascii=False, indent=2)
        print(f"[+] Saved to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
