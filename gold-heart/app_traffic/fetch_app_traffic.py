"""
App Traffic Data Fetcher

Fetches monthly app traffic data across platforms:
  - Web traffic estimates via SimilarWeb (monthly visits, engagement, sources)
  - Google Play Store metrics (installs, rating, reviews)
  - Apple App Store metrics (rating, rating count, version)

Uses Emochi (emochi.com) as the default example.

SimilarWeb data requires an API key for reliable access.
  Get one (free tier available): https://www.similarweb.com/corp/developer/
  Pass via --sw-api-key or env var SIMILARWEB_API_KEY.

Usage:
  python fetch_app_traffic.py                                    # Default: emochi
  python fetch_app_traffic.py --sw-api-key YOUR_KEY              # With SimilarWeb key
  python fetch_app_traffic.py --domain crushon.ai --name CrushOn
  python fetch_app_traffic.py --domain emochi.com --gp-id com.flow.mobile
  python fetch_app_traffic.py --domain emochi.com -o emochi_traffic.json
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta

import requests
from bs4 import BeautifulSoup

# ─── defaults (emochi) ──────────────────────────────────────────────

DEFAULT_DOMAIN = "emochi.com"
DEFAULT_APP_NAME = "Emochi"
DEFAULT_GP_ID = "com.flow.mobile"

# ─── session ─────────────────────────────────────────────────────────


def _make_session() -> requests.Session:
    sess = requests.Session()
    sess.headers.update({
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "application/json, text/html, */*",
    })
    return sess


def _fmt_num(n) -> str:
    if n is None:
        return "N/A"
    if isinstance(n, str):
        return n
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.1f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(int(n))


# ═══════════════════════════════════════════════════════════════════
#  SimilarWeb – monthly web traffic
# ═══════════════════════════════════════════════════════════════════

SW_PUBLIC_API = "https://data.similarweb.com/api/v1/data"
SW_OFFICIAL_API = "https://api.similarweb.com/v1/website"


def fetch_similarweb_traffic(
    domain: str,
    session: requests.Session | None = None,
    api_key: str | None = None,
) -> dict:
    """
    Fetch web traffic data from SimilarWeb.
    Tries in order: official API (if key), public API, Playwright fallback.
    """
    sess = session or _make_session()
    api_key = api_key or os.environ.get("SIMILARWEB_API_KEY")

    if api_key:
        result = _fetch_sw_official(domain, api_key, sess)
        if not result.get("error"):
            return result
        print(f"  [!] Official API failed: {result['error']}", file=sys.stderr)

    # try public (unauthenticated) endpoint
    try:
        resp = sess.get(f"{SW_PUBLIC_API}?domain={domain}", timeout=20)
        if resp.status_code == 200:
            data = resp.json()
            return _parse_similarweb(data, domain)
        print(
            f"  [!] SimilarWeb public API returned {resp.status_code}",
            file=sys.stderr,
        )
    except Exception as e:
        print(f"  [!] SimilarWeb public API error: {e}", file=sys.stderr)

    return _similarweb_playwright_fallback(domain)


def _fetch_sw_official(
    domain: str, api_key: str, sess: requests.Session
) -> dict:
    """Fetch monthly visits from SimilarWeb's official v1 API."""
    now = datetime.now(timezone.utc)
    end = now - relativedelta(months=1)
    start = end - relativedelta(months=5)
    start_str = start.strftime("%Y-%m")
    end_str = end.strftime("%Y-%m")

    base = f"{SW_OFFICIAL_API}/{domain}/total-traffic-and-engagement/visits"
    params = {
        "api_key": api_key,
        "start_date": start_str,
        "end_date": end_str,
        "country": "world",
        "granularity": "monthly",
        "main_domain_only": "false",
    }

    print(f"  [*] SimilarWeb official API ({start_str} → {end_str}) ...")
    try:
        resp = sess.get(base, params=params, timeout=20)
        if resp.status_code != 200:
            return {
                "source": "similarweb",
                "domain": domain,
                "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
            }
        data = resp.json()
        visits = data.get("visits") or []

        monthly_visits = []
        for v in visits:
            monthly_visits.append({
                "month": v.get("date", "")[:7],
                "visits": int(v.get("visits", 0)),
            })

        for i in range(1, len(monthly_visits)):
            prev = monthly_visits[i - 1]["visits"]
            curr = monthly_visits[i]["visits"]
            if prev > 0:
                monthly_visits[i]["change_pct"] = round(
                    (curr - prev) / prev * 100, 1
                )

        return {
            "source": "similarweb",
            "domain": domain,
            "monthly_visits": monthly_visits,
        }
    except Exception as e:
        return {"source": "similarweb", "domain": domain, "error": str(e)}


def _parse_similarweb(data: dict, domain: str) -> dict:
    monthly_raw = data.get("EstimatedMonthlyVisits") or {}
    engagement = data.get("Engagements") or {}

    monthly_visits = []
    for month_str, visits in sorted(monthly_raw.items()):
        monthly_visits.append({
            "month": month_str[:7],
            "visits": int(visits) if visits else 0,
        })

    for i in range(1, len(monthly_visits)):
        prev = monthly_visits[i - 1]["visits"]
        curr = monthly_visits[i]["visits"]
        if prev > 0:
            monthly_visits[i]["change_pct"] = round(
                (curr - prev) / prev * 100, 1
            )

    return {
        "source": "similarweb",
        "domain": domain,
        "global_rank": (data.get("GlobalRank") or {}).get("Rank"),
        "category": data.get("Category"),
        "category_rank": (data.get("CategoryRank") or {}).get("Rank"),
        "monthly_visits": monthly_visits,
        "engagement": {
            "bounce_rate": engagement.get("BounceRate"),
            "pages_per_visit": engagement.get("PagePerVisit"),
            "avg_duration": engagement.get("Duration"),
            "total_visits": engagement.get("Visits"),
        },
        "top_countries": [
            {
                "country": c.get("CountryCode", c.get("Country", "")),
                "share": c.get("Value"),
            }
            for c in (data.get("TopCountryShares") or [])[:5]
        ],
        "traffic_sources": data.get("TrafficSources") or {},
    }


def _similarweb_playwright_fallback(domain: str) -> dict:
    """Fallback: use Playwright to scrape the SimilarWeb overview page."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {
            "source": "similarweb",
            "domain": domain,
            "error": "API blocked; Playwright not installed for fallback",
        }

    sw_url = f"https://www.similarweb.com/website/{domain}/"
    print(f"  [*] Playwright fallback → {sw_url}")

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(
                user_agent=(
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0.0.0 Safari/537.36"
                ),
            )
            page = ctx.new_page()

            api_data = {}

            def _capture(response):
                url = response.url
                if "api" in url and response.status == 200:
                    try:
                        body = response.json()
                        if isinstance(body, dict):
                            if body.get("EstimatedMonthlyVisits"):
                                api_data["traffic"] = body
                    except Exception:
                        pass

            page.on("response", _capture)
            page.goto(sw_url, wait_until="networkidle", timeout=45_000)

            # dismiss cookie / consent banners
            for sel in [
                'button:has-text("Accept")',
                'button:has-text("agree")',
                '[data-test="cookie-banner-close"]',
            ]:
                try:
                    btn = page.query_selector(sel)
                    if btn:
                        btn.click()
                        page.wait_for_timeout(500)
                except Exception:
                    pass

            page.wait_for_timeout(3000)

            if api_data.get("traffic"):
                browser.close()
                return _parse_similarweb(api_data["traffic"], domain)

            html = page.content()
            browser.close()
            return _parse_similarweb_html(html, domain)
    except Exception as e:
        print(f"  [!] Playwright fallback failed: {e}", file=sys.stderr)
        return {"source": "similarweb", "domain": domain, "error": str(e)}


def _parse_similarweb_html(html: str, domain: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    result: dict = {
        "source": "similarweb",
        "domain": domain,
        "monthly_visits": [],
    }

    visits_el = soup.select_one('[data-test="total-visits"]')
    if visits_el:
        result["total_visits_text"] = visits_el.get_text(strip=True)

    for item in soup.select(".engagement-list__item"):
        name_el = item.select_one(".engagement-list__item-name")
        val_el = item.select_one(".engagement-list__item-value")
        if name_el and val_el:
            key = name_el.get_text(strip=True).lower().replace(" ", "_")
            result[key] = val_el.get_text(strip=True)

    # try to extract monthly visits from chart data embedded in scripts
    for script in soup.find_all("script"):
        text = script.string or ""
        m = re.search(r'"monthlyVisitsEstimate"\s*:\s*(\[.+?\])', text)
        if m:
            try:
                visits_arr = json.loads(m.group(1))
                for v in visits_arr:
                    if isinstance(v, dict) and "date" in v:
                        result["monthly_visits"].append({
                            "month": str(v["date"])[:7],
                            "visits": v.get("visits") or v.get("value", 0),
                        })
            except (json.JSONDecodeError, TypeError):
                pass

    return result


# ═══════════════════════════════════════════════════════════════════
#  Google Play Store
# ═══════════════════════════════════════════════════════════════════

GP_SEARCH_URL = "https://play.google.com/store/search"
GP_DETAIL_URL = "https://play.google.com/store/apps/details"


def _search_google_play(
    app_name: str, sess: requests.Session
) -> str | None:
    """Search Google Play for an app and return its package ID."""
    try:
        resp = sess.get(
            GP_SEARCH_URL,
            params={"q": app_name, "c": "apps", "hl": "en"},
            timeout=20,
        )
        if resp.status_code != 200:
            return None
        ids = re.findall(
            r"/store/apps/details\?id=([a-zA-Z0-9._]+)", resp.text
        )
        return ids[0] if ids else None
    except Exception as e:
        print(f"  [!] Google Play search error: {e}", file=sys.stderr)
        return None


def fetch_google_play_data(
    package_id: str | None = None,
    app_name: str | None = None,
    session: requests.Session | None = None,
) -> dict:
    """Fetch app metadata from the Google Play Store page."""
    sess = session or _make_session()

    if not package_id and app_name:
        print(f"  [*] Searching Google Play for '{app_name}' ...")
        package_id = _search_google_play(app_name, sess)
        if package_id:
            print(f"  [+] Found package: {package_id}")
        else:
            print("  [!] App not found on Google Play", file=sys.stderr)
            return {"source": "google_play", "error": "App not found"}

    if not package_id:
        return {"source": "google_play", "error": "No package ID provided"}

    print(f"  [*] Fetching Google Play page for {package_id} ...")
    try:
        resp = sess.get(
            GP_DETAIL_URL,
            params={"id": package_id, "hl": "en", "gl": "us"},
            timeout=20,
        )
        if resp.status_code != 200:
            return {
                "source": "google_play",
                "package_id": package_id,
                "error": f"HTTP {resp.status_code}",
            }
        return _parse_google_play_page(resp.text, package_id)
    except Exception as e:
        return {
            "source": "google_play",
            "package_id": package_id,
            "error": str(e),
        }


def _parse_google_play_page(html: str, package_id: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    result: dict = {
        "source": "google_play",
        "package_id": package_id,
        "url": f"https://play.google.com/store/apps/details?id={package_id}",
    }

    title_el = soup.select_one('h1[itemprop="name"]') or soup.select_one("h1")
    if title_el:
        result["name"] = title_el.get_text(strip=True)

    # AF_initDataCallback contains all structured data on the page
    all_script_text = ""
    for script in soup.find_all("script"):
        text = script.string or ""
        all_script_text += text

        if "installs" not in result:
            m = re.search(r'"(\d[\d,]*\+?)\s*downloads?"', text, re.I)
            if m:
                result["installs"] = m.group(1)

        if "rating" not in result:
            m = re.search(r'\[(\d\.\d)\d*,\s*\d+\]', text)
            if m:
                result["rating"] = float(m.group(1))

    # extract rating count from script data (pattern: [rating, count])
    if "rating_count" not in result:
        m = re.search(r'\[(\d\.\d)\d*,(\d+)\]', all_script_text)
        if m:
            result.setdefault("rating", float(m.group(1)))
            result["rating_count"] = int(m.group(2))

    # extract developer name
    dev_el = soup.select_one('a[href*="/store/apps/dev"]')
    if dev_el:
        result["developer"] = dev_el.get_text(strip=True)

    page_text = soup.get_text(" ", strip=True)
    if "installs" not in result:
        for pat in [
            r"([\d,]+[KMB]?\+?)\s+downloads",
            r"([\d,]+[KMB]?\+?)\s+installs",
        ]:
            m = re.search(pat, page_text, re.I)
            if m:
                result["installs"] = m.group(1)
                break

    if "rating" not in result:
        m = re.search(r"(\d\.\d)\s*star", page_text, re.I)
        if m:
            result["rating"] = float(m.group(1))

    for meta in soup.find_all("meta"):
        prop = meta.get("name", "") or meta.get("property", "")
        if "description" in prop.lower() and not result.get("description"):
            result["description"] = (meta.get("content") or "")[:300]

    return result


# ═══════════════════════════════════════════════════════════════════
#  Apple App Store (iTunes API)
# ═══════════════════════════════════════════════════════════════════

ITUNES_SEARCH = "https://itunes.apple.com/search"
ITUNES_LOOKUP = "https://itunes.apple.com/lookup"


def fetch_ios_data(
    app_name: str | None = None,
    app_id: int | None = None,
    session: requests.Session | None = None,
) -> dict:
    """Fetch app metadata from the Apple App Store (iTunes API)."""
    sess = session or _make_session()
    if app_id:
        return _lookup_ios(app_id, sess)
    if app_name:
        return _search_ios(app_name, sess)
    return {"source": "app_store", "error": "No app name or ID provided"}


def _search_ios(name: str, sess: requests.Session) -> dict:
    print(f"  [*] Searching App Store for '{name}' ...")

    search_terms = [name, f"{name} ai chat", f"{name} chat"]
    all_results: list[dict] = []

    for term in search_terms:
        try:
            resp = sess.get(
                ITUNES_SEARCH,
                params={
                    "term": term,
                    "entity": "software",
                    "country": "us",
                    "limit": 10,
                },
                timeout=20,
            )
            all_results.extend(resp.json().get("results", []))
        except Exception:
            continue

    seen_ids: set[int] = set()
    unique: list[dict] = []
    for r in all_results:
        tid = r.get("trackId")
        if tid and tid not in seen_ids:
            seen_ids.add(tid)
            unique.append(r)

    if not unique:
        return {"source": "app_store", "error": f"No results for '{name}'"}

    # score results: prefer exact name match, then substring match
    name_lower = name.lower()
    best = None
    best_score = -1
    for r in unique:
        rname = (r.get("trackName") or "").lower()
        score = 0
        if rname == name_lower:
            score = 100
        elif rname.startswith(name_lower):
            score = 80
        elif name_lower in rname:
            score = 60
        rating_count = r.get("userRatingCount") or 0
        score += min(rating_count / 1000, 20)
        if score > best_score:
            best_score = score
            best = r

    if best is None or best_score < 70:
        names = [r.get("trackName", "?") for r in unique[:5]]
        print(f"  [!] No exact match found. Closest: {names}", file=sys.stderr)
        return {
            "source": "app_store",
            "error": f"No iOS app matching '{name}' (closest: {names[0]})",
            "closest_match": _normalize_ios(unique[0]) if unique else None,
        }

    print(
        f"  [+] Found: {best.get('trackName')} "
        f"(ID: {best.get('trackId')})"
    )
    return _normalize_ios(best)


def _lookup_ios(app_id: int, sess: requests.Session) -> dict:
    print(f"  [*] Looking up App Store ID {app_id} ...")
    try:
        resp = sess.get(
            ITUNES_LOOKUP,
            params={"id": app_id, "country": "us"},
            timeout=20,
        )
        results = resp.json().get("results", [])
        if not results:
            return {
                "source": "app_store",
                "app_id": app_id,
                "error": "Not found",
            }
        return _normalize_ios(results[0])
    except Exception as e:
        return {"source": "app_store", "app_id": app_id, "error": str(e)}


def _normalize_ios(r: dict) -> dict:
    return {
        "source": "app_store",
        "app_id": r.get("trackId"),
        "name": r.get("trackName"),
        "bundle_id": r.get("bundleId"),
        "developer": r.get("artistName"),
        "rating": r.get("averageUserRating"),
        "rating_count": r.get("userRatingCount"),
        "current_version": r.get("version"),
        "release_date": r.get("releaseDate"),
        "current_version_date": r.get("currentVersionReleaseDate"),
        "price": r.get("formattedPrice"),
        "primary_genre": r.get("primaryGenreName"),
        "genres": r.get("genres"),
        "description": (r.get("description") or "")[:300],
        "url": r.get("trackViewUrl"),
        "icon_url": r.get("artworkUrl512") or r.get("artworkUrl100"),
        "content_rating": r.get("contentAdvisoryRating"),
        "minimum_os": r.get("minimumOsVersion"),
    }


# ═══════════════════════════════════════════════════════════════════
#  Sensor Tower – app download & revenue estimates
# ═══════════════════════════════════════════════════════════════════

ST_API_IOS = "https://app.sensortower.com/api/ios/apps"
ST_API_ANDROID = "https://app.sensortower.com/api/android/apps"


def fetch_sensortower_data(
    gp_id: str | None = None,
    ios_id: int | str | None = None,
    ios_name: str | None = None,
    session: requests.Session | None = None,
) -> dict:
    """
    Fetch app download/revenue estimates from Sensor Tower's public API.
    Returns data for both Android and iOS when identifiers are available.
    """
    sess = session or _make_session()
    result: dict = {"source": "sensortower", "android": None, "ios": None}

    if gp_id:
        result["android"] = _fetch_st_android(gp_id, sess)

    if ios_id:
        result["ios"] = _fetch_st_ios(str(ios_id), sess)
    elif ios_name:
        apple_id = _resolve_ios_id(ios_name, sess)
        if apple_id:
            result["ios"] = _fetch_st_ios(str(apple_id), sess)
        else:
            result["ios"] = {"error": f"Could not find iOS app '{ios_name}'"}

    return result


def _resolve_ios_id(name: str, sess: requests.Session) -> int | None:
    """Use iTunes Search API to find an Apple app ID by name."""
    try:
        resp = sess.get(
            ITUNES_SEARCH,
            params={"term": name, "entity": "software", "country": "us", "limit": 5},
            timeout=15,
        )
        for r in resp.json().get("results", []):
            rname = (r.get("trackName") or "").lower()
            if name.lower() in rname or rname.startswith(name.lower()):
                return r.get("trackId")
    except Exception:
        pass
    return None


def _fetch_st_android(package_id: str, sess: requests.Session) -> dict:
    print(f"  [*] Sensor Tower Android → {package_id}")
    try:
        resp = sess.get(
            f"{ST_API_ANDROID}/{package_id}",
            params={"country": "US"},
            timeout=20,
        )
        if resp.status_code != 200:
            return {"package_id": package_id, "error": f"HTTP {resp.status_code}"}
        return _parse_st_app(resp.json(), "android", package_id)
    except Exception as e:
        return {"package_id": package_id, "error": str(e)}


def _fetch_st_ios(apple_id: str, sess: requests.Session) -> dict:
    print(f"  [*] Sensor Tower iOS → {apple_id}")
    try:
        resp = sess.get(
            f"{ST_API_IOS}/{apple_id}",
            params={"country": "US"},
            timeout=20,
        )
        if resp.status_code != 200:
            return {"app_id": apple_id, "error": f"HTTP {resp.status_code}"}
        return _parse_st_app(resp.json(), "ios", apple_id)
    except Exception as e:
        return {"app_id": apple_id, "error": str(e)}


def _parse_st_app(data: dict, platform: str, app_id: str) -> dict:
    dl = data.get("worldwide_last_month_downloads") or {}
    rev = data.get("worldwide_last_month_revenue") or {}

    revenue_cents = rev.get("value", 0)
    revenue_usd = revenue_cents / 100 if revenue_cents else 0

    rankings = data.get("category_rankings") or {}

    result = {
        "platform": platform,
        "app_id": app_id,
        "name": data.get("name"),
        "publisher": data.get("publisher_name"),
        "last_month_downloads": dl.get("value"),
        "last_month_revenue_usd": revenue_usd,
        "installs_range": data.get("installs"),
        "rating": data.get("rating"),
        "rating_count": data.get("rating_count"),
        "top_countries": data.get("top_countries") or [],
        "content_rating": data.get("content_rating"),
        "rankings": {},
    }

    # flatten category rankings for the report
    for device in ["iphone", "ipad"]:
        device_data = rankings.get(device) or {}
        for rank_type in ["top_free", "top_grossing"]:
            rt = device_data.get(rank_type) or {}
            overall = rt.get("all_categories")
            cats = rt.get("primary_categories") or []
            cat_rank = None
            for c in cats:
                if isinstance(c, dict):
                    cat_rank = list(c.values())[0]
                    break
            if overall or cat_rank:
                key = f"{device}_{rank_type}"
                result["rankings"][key] = {
                    "overall": overall,
                    "category": cat_rank,
                }

    return result


# ═══════════════════════════════════════════════════════════════════
#  Aggregation & Report
# ═══════════════════════════════════════════════════════════════════


def fetch_all_traffic(
    domain: str = DEFAULT_DOMAIN,
    app_name: str = DEFAULT_APP_NAME,
    gp_id: str | None = None,
    ios_id: int | None = None,
    sw_api_key: str | None = None,
) -> dict:
    """Orchestrate fetching from all sources."""
    if gp_id is None and domain == DEFAULT_DOMAIN:
        gp_id = DEFAULT_GP_ID

    session = _make_session()
    result = {
        "app_name": app_name,
        "domain": domain,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "web_traffic": None,
        "google_play": None,
        "app_store": None,
        "sensor_tower": None,
    }

    print(f"\n{'=' * 60}")
    print(f"[1/4] Web traffic  →  {domain}")
    print(f"{'=' * 60}")
    result["web_traffic"] = fetch_similarweb_traffic(
        domain, session, api_key=sw_api_key,
    )
    time.sleep(1)

    print(f"\n{'=' * 60}")
    print(f"[2/4] Google Play  →  {gp_id or app_name}")
    print(f"{'=' * 60}")
    result["google_play"] = fetch_google_play_data(
        package_id=gp_id, app_name=app_name, session=session,
    )
    time.sleep(1)

    print(f"\n{'=' * 60}")
    print(f"[3/4] App Store    →  {ios_id or app_name}")
    print(f"{'=' * 60}")
    result["app_store"] = fetch_ios_data(
        app_name=app_name, app_id=ios_id, session=session,
    )
    time.sleep(1)

    # resolve IDs for Sensor Tower from earlier results
    st_ios_id = ios_id
    ios_data = result.get("app_store") or {}
    if not st_ios_id and not ios_data.get("error") and ios_data.get("app_id"):
        st_ios_id = ios_data["app_id"]

    st_gp_id = gp_id
    gp_data = result.get("google_play") or {}
    if not st_gp_id and gp_data.get("package_id"):
        st_gp_id = gp_data["package_id"]

    # only search iOS by name if App Store search didn't already fail
    st_ios_name = app_name if not ios_data.get("error") else None

    print(f"\n{'=' * 60}")
    print(f"[4/4] Sensor Tower (downloads & revenue)")
    print(f"{'=' * 60}")
    result["sensor_tower"] = fetch_sensortower_data(
        gp_id=st_gp_id, ios_id=st_ios_id, ios_name=st_ios_name, session=session,
    )

    return result


# ─── pretty print ────────────────────────────────────────────────────


def print_report(data: dict):
    """Print a human-readable traffic report."""
    hline = "=" * 60

    print(f"\n{hline}")
    print(f"  APP TRAFFIC REPORT: {data['app_name']}")
    print(f"  Domain:  {data['domain']}")
    print(f"  Fetched: {data['fetched_at']}")
    print(hline)

    _print_web_section(data.get("web_traffic") or {})
    _print_gp_section(data.get("google_play") or {})
    _print_ios_section(data.get("app_store") or {})
    _print_st_section(data.get("sensor_tower") or {})

    print(hline)
    print()


def _print_web_section(web: dict):
    print(f"\n--- Monthly Web Traffic (SimilarWeb) ---")

    if web.get("error"):
        print(f"  Error: {web['error']}")
        return

    monthly = web.get("monthly_visits") or []
    if not monthly:
        print("  No monthly data available.")
        print("  Tip: set --sw-api-key or env SIMILARWEB_API_KEY for reliable data.")
        print("  Free key: https://www.similarweb.com/corp/developer/")
        return

    rank = web.get("global_rank")
    cat = web.get("category", "N/A")
    cat_rank = web.get("category_rank")
    print(f"  Global Rank:   {rank:,}" if isinstance(rank, int) else f"  Global Rank:   {rank or 'N/A'}")
    print(f"  Category:      {cat}")
    if isinstance(cat_rank, int):
        print(f"  Category Rank: #{cat_rank:,}")

    recent = monthly[-6:]
    print(f"\n  {'Month':<12} {'Visits':>14} {'Change':>10}")
    print(f"  {'-' * 38}")
    for m in recent:
        v = m["visits"]
        v_str = f"{v:>14,}" if v else f"{'N/A':>14}"
        c = m.get("change_pct")
        c_str = f"{c:>+9.1f}%" if c is not None else f"{'—':>10}"
        print(f"  {m['month']:<12} {v_str} {c_str}")

    eng = web.get("engagement") or {}
    if any(eng.values()):
        print(f"\n  Engagement:")
        if eng.get("bounce_rate"):
            print(f"    Bounce Rate:   {float(eng['bounce_rate']) * 100:.1f}%")
        if eng.get("pages_per_visit"):
            print(f"    Pages/Visit:   {float(eng['pages_per_visit']):.2f}")
        if eng.get("avg_duration"):
            dur = float(eng["avg_duration"])
            print(f"    Avg Duration:  {int(dur // 60)}m {int(dur % 60)}s")

    countries = web.get("top_countries") or []
    if countries:
        print(f"\n  Top Countries:")
        for c in countries[:5]:
            share = c.get("share")
            if share:
                print(f"    {c.get('country', '??'):>5}: {float(share) * 100:.1f}%")

    sources = web.get("traffic_sources") or {}
    if sources:
        print(f"\n  Traffic Sources:")
        labels = {
            "Social": "Social",
            "Paid Referrals": "Paid Ref",
            "Mail": "Mail",
            "Search": "Search",
            "Direct": "Direct",
            "Referrals": "Referrals",
        }
        for key, label in labels.items():
            val = sources.get(key)
            if val is not None:
                print(f"    {label:<12} {float(val) * 100:5.1f}%")


def _print_gp_section(gp: dict):
    print(f"\n--- Google Play ---")
    if gp.get("error"):
        print(f"  Status: {gp['error']}")
        return
    print(f"  Name:      {gp.get('name', 'N/A')}")
    print(f"  Package:   {gp.get('package_id', 'N/A')}")
    print(f"  Developer: {gp.get('developer', 'N/A')}")
    print(f"  Installs:  {gp.get('installs', 'N/A')}")
    rating = gp.get("rating")
    rc = gp.get("rating_count")
    r_str = f"{rating}" if rating else "N/A"
    if rc:
        r_str += f" ({rc:,} ratings)"
    print(f"  Rating:    {r_str}")
    print(f"  URL:       {gp.get('url', 'N/A')}")


def _print_ios_section(ios: dict):
    print(f"\n--- iOS App Store ---")
    if ios.get("error"):
        print(f"  Status: {ios['error']}")
        return
    print(f"  Name:     {ios.get('name', 'N/A')}")
    print(f"  Bundle:   {ios.get('bundle_id', 'N/A')}")
    rating = ios.get("rating")
    count = ios.get("rating_count")
    r_str = f"{rating:.1f}" if isinstance(rating, (int, float)) else "N/A"
    if count:
        r_str += f" ({count:,} ratings)"
    print(f"  Rating:   {r_str}")
    print(f"  Version:  {ios.get('current_version', 'N/A')}")
    print(f"  Price:    {ios.get('price', 'N/A')}")
    print(f"  Genre:    {ios.get('primary_genre', 'N/A')}")
    print(f"  Release:  {(ios.get('release_date') or 'N/A')[:10]}")
    print(f"  Developer:{ios.get('developer', 'N/A')}")
    print(f"  URL:      {ios.get('url', 'N/A')}")


def _print_st_section(st: dict):
    print(f"\n--- Sensor Tower (Download & Revenue Estimates) ---")
    if not st or st.get("error"):
        print(f"  Error: {st.get('error', 'No data')}")
        return

    for label, key in [("Android", "android"), ("iOS", "ios")]:
        d = st.get(key)
        if not d:
            continue
        if d.get("error"):
            print(f"\n  [{label}] {d['error']}")
            continue

        dl = d.get("last_month_downloads")
        rev = d.get("last_month_revenue_usd", 0)
        dl_str = _fmt_num(dl) if dl else "N/A"
        rev_str = f"${rev:,.0f}" if rev else "N/A"

        print(f"\n  [{label}] {d.get('name', 'N/A')}")
        print(f"    Last Month Downloads:  {dl_str}")
        print(f"    Last Month Revenue:    {rev_str}")

        inst = d.get("installs_range")
        if inst:
            print(f"    Total Installs:        {inst}")

        rating = d.get("rating")
        rc = d.get("rating_count")
        if rating:
            r_str = f"{rating:.1f}"
            if rc:
                r_str += f" ({rc:,} ratings)"
            print(f"    Rating:                {r_str}")

        countries = d.get("top_countries")
        if countries:
            print(f"    Top Countries:         {', '.join(countries[:5])}")

        rankings = d.get("rankings") or {}
        if rankings:
            print(f"    Rankings:")
            rank_labels = {
                "iphone_top_free": "iPhone Free",
                "iphone_top_grossing": "iPhone Grossing",
                "ipad_top_free": "iPad Free",
                "ipad_top_grossing": "iPad Grossing",
            }
            for rk, rl in rank_labels.items():
                rv = rankings.get(rk)
                if rv:
                    parts = []
                    if rv.get("overall"):
                        parts.append(f"Overall #{rv['overall']}")
                    if rv.get("category"):
                        parts.append(f"Category #{rv['category']}")
                    if parts:
                        print(f"      {rl:<18} {', '.join(parts)}")


# ═══════════════════════════════════════════════════════════════════
#  CLI
# ═══════════════════════════════════════════════════════════════════


def main():
    parser = argparse.ArgumentParser(
        description="Fetch app traffic data (web + Google Play + iOS)"
    )
    parser.add_argument(
        "--domain", type=str, default=DEFAULT_DOMAIN,
        help=f"Website domain (default: {DEFAULT_DOMAIN})",
    )
    parser.add_argument(
        "--name", type=str, default=DEFAULT_APP_NAME,
        help=f"App name for store search (default: {DEFAULT_APP_NAME})",
    )
    parser.add_argument(
        "--gp-id", type=str, default=None,
        help="Google Play package ID (auto-search if omitted)",
    )
    parser.add_argument(
        "--ios-id", type=int, default=None,
        help="iOS App Store numeric ID (auto-search if omitted)",
    )
    parser.add_argument(
        "--sw-api-key", type=str, default=None,
        help="SimilarWeb API key (or set env SIMILARWEB_API_KEY)",
    )
    parser.add_argument(
        "--output", "-o", type=str, default=None,
        help="Save full results to JSON file",
    )
    args = parser.parse_args()

    data = fetch_all_traffic(
        domain=args.domain,
        app_name=args.name,
        gp_id=args.gp_id,
        ios_id=args.ios_id,
        sw_api_key=args.sw_api_key,
    )

    print_report(data)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        print(f"[+] Saved to {args.output}")


if __name__ == "__main__":
    main()
