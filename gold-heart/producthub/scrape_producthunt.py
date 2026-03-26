"""
ProductHunt AI Character Product Scraper

Scrapes weekly AI-Character-related product launches from ProductHunt
via the official GraphQL API v2.

Setup:
  1. Visit https://www.producthunt.com/v2/oauth/applications
  2. Create an application → copy the "Developer Token"
  3. export PH_TOKEN="your_token_here"

Usage:
  python producthub/scrape_producthunt.py                          # This week
  python producthub/scrape_producthunt.py --weeks 4                # Last 4 weeks
  python producthub/scrape_producthunt.py --topic chatbots         # Specific topic only
  python producthub/scrape_producthunt.py --no-filter              # Skip keyword filter
  python producthub/scrape_producthunt.py --list-topics            # Browse PH topics
  python producthub/scrape_producthunt.py -o producthub/data/      # Save to directory
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

PH_API_URL = "https://api.producthunt.com/v2/api/graphql"
PH_BASE = "https://www.producthunt.com"

AI_TOPIC_SLUGS = [
    "artificial-intelligence",
    "chatbots",
    "generative-ai",
    "tech",
]

CHARACTER_KEYWORDS = [
    r"\bcharacter\b",
    r"\bcompanion\b",
    r"\brole\s*play\b",
    r"\bgirlfriend\b",
    r"\bboyfriend\b",
    r"\bnpc\b",
    r"\bpersona\b",
    r"\bavatar\b",
    r"\bchat\s*bot\b",
    r"\bvirtual\s+friend\b",
    r"\bai\s+friend\b",
    r"\bai\s+chat\b",
    r"\bconversation\b",
    r"\bvoice\s+ai\b",
    r"\bai\s+agent\b",
    r"\bai\s+assistant\b",
    r"\bdigital\s+human\b",
    r"\bai\s+tutor\b",
]

POSTS_QUERY = """
query GetPosts($topic: String!, $postedAfter: DateTime!, $postedBefore: DateTime!, $first: Int!, $after: String) {
  posts(
    topic: $topic
    postedAfter: $postedAfter
    postedBefore: $postedBefore
    order: VOTES
    first: $first
    after: $after
  ) {
    totalCount
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        name
        slug
        tagline
        description
        url
        website
        votesCount
        commentsCount
        reviewsCount
        reviewsRating
        createdAt
        featuredAt
        dailyRank
        weeklyRank
        thumbnail {
          url
        }
        topics(first: 10) {
          edges {
            node {
              name
              slug
            }
          }
        }
        makers {
          id
          name
          username
        }
        productLinks {
          url
          type
        }
      }
    }
  }
}
"""

TOPICS_QUERY = """
query ListTopics($first: Int!, $after: String) {
  topics(first: $first, after: $after, order: NEWEST) {
    totalCount
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        name
        slug
        postsCount
      }
    }
  }
}
"""

PER_PAGE = 20


def _get_token(cli_token: str | None = None) -> str:
    token = cli_token or os.environ.get("PH_TOKEN", "")
    if not token:
        print(
            "[!] No ProductHunt API token.\n"
            "    1. Go to https://www.producthunt.com/v2/oauth/applications\n"
            "    2. Create an app → copy Developer Token\n"
            "    3. export PH_TOKEN='your_token'\n"
            "    Or pass --token YOUR_TOKEN",
            file=sys.stderr,
        )
        sys.exit(1)
    return token


def _make_session(token: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {token}",
        "Host": "api.producthunt.com",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
    })
    return session


def _gql(session: requests.Session, query: str, variables: dict) -> dict:
    resp = session.post(
        PH_API_URL,
        json={"query": query, "variables": variables},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    return data["data"]


def _normalize_post(node: dict) -> dict:
    topics = []
    for edge in (node.get("topics") or {}).get("edges", []):
        t = edge.get("node", {})
        topics.append({"name": t.get("name", ""), "slug": t.get("slug", "")})

    makers = []
    for m in node.get("makers") or []:
        makers.append({
            "name": m.get("name", ""),
            "username": m.get("username", ""),
            "profile_url": f"{PH_BASE}/@{m['username']}" if m.get("username") else "",
        })

    product_links = []
    for pl in node.get("productLinks") or []:
        product_links.append({"url": pl.get("url", ""), "type": pl.get("type", "")})

    thumb = node.get("thumbnail") or {}

    return {
        "id": node.get("id", ""),
        "name": node.get("name", ""),
        "slug": node.get("slug", ""),
        "tagline": node.get("tagline", ""),
        "description": node.get("description", ""),
        "url": node.get("url", ""),
        "website": node.get("website", ""),
        "votes_count": node.get("votesCount", 0),
        "comments_count": node.get("commentsCount", 0),
        "reviews_count": node.get("reviewsCount", 0),
        "reviews_rating": node.get("reviewsRating", 0.0),
        "created_at": node.get("createdAt", ""),
        "featured_at": node.get("featuredAt", ""),
        "daily_rank": node.get("dailyRank"),
        "weekly_rank": node.get("weeklyRank"),
        "thumbnail_url": thumb.get("url", ""),
        "topics": topics,
        "makers": makers,
        "product_links": product_links,
    }


def _matches_keywords(post: dict) -> bool:
    text = " ".join([
        post.get("name", ""),
        post.get("tagline", ""),
        post.get("description", ""),
    ]).lower()
    return any(re.search(kw, text, re.IGNORECASE) for kw in CHARACTER_KEYWORDS)


def fetch_posts_by_topic(
    session: requests.Session,
    topic_slug: str,
    posted_after: str,
    posted_before: str,
    max_pages: int = 10,
) -> list[dict]:
    all_posts = []
    cursor = None

    for page in range(1, max_pages + 1):
        variables = {
            "topic": topic_slug,
            "postedAfter": posted_after,
            "postedBefore": posted_before,
            "first": PER_PAGE,
        }
        if cursor:
            variables["after"] = cursor

        try:
            data = _gql(session, POSTS_QUERY, variables)
        except Exception as e:
            print(f"  [!] Error fetching topic={topic_slug} page={page}: {e}", file=sys.stderr)
            break

        conn = data.get("posts", {})
        edges = conn.get("edges", [])
        if not edges:
            break

        for edge in edges:
            all_posts.append(_normalize_post(edge["node"]))

        page_info = conn.get("pageInfo", {})
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

        time.sleep(0.5)

    return all_posts


def fetch_topics(session: requests.Session, max_pages: int = 5) -> list[dict]:
    all_topics = []
    cursor = None

    for _ in range(max_pages):
        variables: dict = {"first": 50}
        if cursor:
            variables["after"] = cursor

        data = _gql(session, TOPICS_QUERY, variables)
        conn = data.get("topics", {})
        edges = conn.get("edges", [])
        if not edges:
            break

        for edge in edges:
            n = edge["node"]
            all_topics.append({
                "name": n.get("name", ""),
                "slug": n.get("slug", ""),
                "posts_count": n.get("postsCount", 0),
            })

        page_info = conn.get("pageInfo", {})
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")

    return all_topics


def scrape_weekly(
    token: str,
    weeks: int = 1,
    topics: list[str] | None = None,
    keyword_filter: bool = True,
) -> dict:
    """
    Scrape AI-character-related products from the past N weeks.
    Returns {week_label: [posts]}.
    """
    session = _make_session(token)
    topic_slugs = topics or AI_TOPIC_SLUGS
    now = datetime.now(timezone.utc)
    results: dict[str, list[dict]] = {}

    for w in range(weeks):
        week_end = now - timedelta(weeks=w)
        week_start = week_end - timedelta(weeks=1)
        label = f"{week_start.strftime('%Y-%m-%d')}_{week_end.strftime('%Y-%m-%d')}"
        after_str = week_start.isoformat()
        before_str = week_end.isoformat()

        print(f"\n{'=' * 60}")
        print(f"Week: {label}")
        print(f"{'=' * 60}")

        seen: dict[str, dict] = {}

        for slug in topic_slugs:
            print(f"  [*] Topic: {slug} ...", end=" ", flush=True)
            posts = fetch_posts_by_topic(session, slug, after_str, before_str)
            new_count = 0
            for p in posts:
                if p["id"] not in seen:
                    seen[p["id"]] = p
                    new_count += 1
            print(f"{len(posts)} posts ({new_count} new)")
            time.sleep(0.3)

        all_posts = list(seen.values())

        if keyword_filter:
            filtered = [p for p in all_posts if _matches_keywords(p)]
            print(f"  [+] {len(all_posts)} total → {len(filtered)} after keyword filter")
        else:
            filtered = all_posts
            print(f"  [+] {len(filtered)} total (no keyword filter)")

        filtered.sort(key=lambda p: p["votes_count"], reverse=True)
        results[label] = filtered

    return results


def _print_summary(posts: list[dict], limit: int = 20):
    print(f"\n{'─' * 60}")
    print(f"Total: {len(posts)} products")
    print(f"{'─' * 60}")
    for i, p in enumerate(posts[:limit], 1):
        rank_str = ""
        if p.get("weekly_rank"):
            rank_str = f" (Weekly #{p['weekly_rank']})"
        elif p.get("daily_rank"):
            rank_str = f" (Daily #{p['daily_rank']})"
        print(f"\n  {i}. {p['name']}{rank_str}")
        print(f"     {p['tagline']}")
        print(f"     Votes: {p['votes_count']}  Comments: {p['comments_count']}")
        topics_str = ", ".join(t["name"] for t in p.get("topics", [])[:5])
        if topics_str:
            print(f"     Topics: {topics_str}")
        if p.get("website"):
            print(f"     Website: {p['website']}")
        print(f"     PH: {p['url']}")
    if len(posts) > limit:
        print(f"\n  ... and {len(posts) - limit} more products")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Scrape AI Character products from ProductHunt (weekly)"
    )
    parser.add_argument("--token", type=str, default=None,
                        help="PH API developer token (or set PH_TOKEN env)")
    parser.add_argument("--weeks", type=int, default=1,
                        help="Number of past weeks to scrape (default: 1)")
    parser.add_argument("--topic", type=str, default=None,
                        help="Scrape a specific topic slug only")
    parser.add_argument("--no-filter", action="store_true",
                        help="Skip keyword filtering, return all posts from AI topics")
    parser.add_argument("--list-topics", action="store_true",
                        help="List available PH topics and exit")
    parser.add_argument("--output", "-o", type=str, default=None,
                        help="Output directory for JSON files")
    args = parser.parse_args()

    token = _get_token(args.token)

    if args.list_topics:
        session = _make_session(token)
        topics = fetch_topics(session)
        print(f"{'Name':<40} {'Slug':<35} {'Posts':>8}")
        print("─" * 85)
        for t in sorted(topics, key=lambda x: x["posts_count"], reverse=True):
            print(f"{t['name']:<40} {t['slug']:<35} {t['posts_count']:>8,}")
        return

    topics = [args.topic] if args.topic else None

    results = scrape_weekly(
        token=token,
        weeks=args.weeks,
        topics=topics,
        keyword_filter=not args.no_filter,
    )

    out_dir = args.output or "producthub/data"
    os.makedirs(out_dir, exist_ok=True)

    total_products = 0
    for week_label, posts in results.items():
        total_products += len(posts)
        path = os.path.join(out_dir, f"ph_ai_character_{week_label}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(posts, f, ensure_ascii=False, indent=2)
        print(f"[+] {len(posts)} products → {path}")
        _print_summary(posts)

    summary_path = os.path.join(out_dir, "latest_summary.json")
    summary = {
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "weeks": args.weeks,
        "topics": topics or AI_TOPIC_SLUGS,
        "keyword_filter": not args.no_filter,
        "total_products": total_products,
        "weeks_data": {k: len(v) for k, v in results.items()},
    }
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(f"\n{'=' * 60}")
    print(f"Done! {total_products} AI character products across {args.weeks} week(s)")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
