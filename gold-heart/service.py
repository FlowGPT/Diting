"""
Golden Heart Scraper Service

给 openclaw 调用的 HTTP 服务，封装 polybuzz / joyland / talkie / emochi / spicychat / crushon / rolechar / privee / seaart / characterai 十个爬虫。
每爬到一个 bot 就立即逐条 push 到 openclaw 数据库。
"""

import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

import requests as _http
from flask import Flask, request, jsonify

import scrape_polybuzz as pb
import scrape_joyland as jl
import scrape_talkie as tk
import scrape_emochi as em
import scrape_spicychat as sc
import scrape_crushon as cr
import scrape_rolechar as rc
import scrape_privee as pv
import scrape_seaart as sa
import scrape_characterai as cai
from social.reddit import RedditClient, DEFAULT_BRANDS, AI_CHARACTER_SUBREDDITS, save_results
import producthub as ph
from website_short.scrape_website_info import scrape_website_info as _ws_scrape

# ── 配置 ──────────────────────────────────────────────────────────────
OPENCLAW_URL = os.environ.get("OPENCLAW_PUSH_URL", "http://localhost:5142/api/bots/push")
DEFAULT_PORT = int(os.environ.get("PORT", "5200"))

# ── Flask app ─────────────────────────────────────────────────────────
app = Flask(__name__)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


# ── 工具函数 ──────────────────────────────────────────────────────────
def _make_job(scraper: str, config: dict) -> dict:
    jid = uuid.uuid4().hex[:12]
    job = {
        "id": jid,
        "scraper": scraper,
        "config": config,
        "status": "pending",
        "progress": {
            "phases_total": 0,
            "phases_done": 0,
            "current_phase": "",
            "bots_scraped": 0,
            "bots_pushed": 0,
            "push_added": 0,
            "push_updated": 0,
            "push_failed": 0,
            "errors": [],
        },
        "started_at": None,
        "finished_at": None,
        "error": None,
        "_cancel": threading.Event(),
    }
    with _lock:
        _jobs[jid] = job
    return job


def _pub(job: dict) -> dict:
    return {k: v for k, v in job.items() if not k.startswith("_")}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _log(job: dict, msg: str):
    print(f"[{job['id']}] {msg}")


def _push_one(card: dict, competitor: str) -> tuple:
    payload = {**card, "competitor": competitor}
    resp = _http.post(OPENCLAW_URL, json=payload)
    resp.raise_for_status()
    d = resp.json()
    return d.get("added", 0), d.get("updated", 0)


def _push_cards(job: dict, cards: list, competitor: str):
    """逐条推送，更新 job progress。"""
    p = job["progress"]
    for card in cards:
        if job["_cancel"].is_set():
            return
        try:
            added, updated = _push_one(card, competitor)
            p["bots_pushed"] += 1
            p["push_added"] += added
            p["push_updated"] += updated
        except Exception as e:
            p["push_failed"] += 1
            if len(p["errors"]) < 50:
                p["errors"].append(f"push {card.get('name', '?')}: {e}")


VENV_PYTHON = "/Users/cuishijie/.openclaw/workspace/diting/.venv/bin/python3"
VEC_UPDATE = "/Users/cuishijie/.openclaw/workspace/diting/scripts/vec_update.py"


def _post_job_hook(job: dict):
    """job 完成后异步触发向量增量更新 + 垂类分析"""
    import subprocess
    added = job.get("progress", {}).get("push_added", 0)
    if added == 0:
        return
    since = (job.get("started_at") or "")[:10]
    if not since:
        return
    _log(job, f"[hook] 触发向量更新 since={since} (新增 {added} bots)")
    try:
        subprocess.Popen(
            [VENV_PYTHON, VEC_UPDATE, "--since", since, "--analyze"],
            stdout=open("/tmp/vec_update.log", "a"),
            stderr=subprocess.STDOUT,
        )
    except Exception as e:
        _log(job, f"[hook] 向量更新启动失败: {e}")


# ── Workers ───────────────────────────────────────────────────────────

def _polybuzz_worker(job: dict):
    cfg = job["config"]
    tags = cfg.get("tags", list(pb.TAG_MAP.keys()))
    no_greeting = cfg.get("no_greeting", False)
    concurrency = cfg.get("concurrency", 0)
    cuid = cfg.get("cuid", "")
    tag_delay = cfg.get("tag_delay", 3.0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(tags)

    session = pb._make_session()
    if not cuid:
        cuid = pb.obtain_cuid(session)
    if not cuid:
        job["status"] = "failed"
        job["error"] = "无法获取 cuid"
        job["finished_at"] = _now()
        return

    for ti, tag in enumerate(tags):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = tag
        _log(job, f"polybuzz [{ti+1}/{len(tags)}] tag={tag}")

        try:
            cards = pb.scrape_api(tag, session=session, cuid=cuid)
        except Exception as e:
            p["errors"].append(f"scrape {tag}: {e}")
            p["phases_done"] = ti + 1
            continue

        if not no_greeting:
            _log(job, f"greetings {len(cards)}")
            cards = pb.enrich_with_greetings(cards, session=session, concurrency=concurrency)

        p["bots_scraped"] += len(cards)
        _push_cards(job, cards, "polybuzz")
        p["phases_done"] = ti + 1
        _log(job, f"  → {len(cards)} bots pushed")

        if ti < len(tags) - 1 and tag_delay > 0:
            time.sleep(tag_delay)

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"polybuzz done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _joyland_worker(job: dict):
    from playwright.sync_api import sync_playwright

    cfg = job["config"]
    categories = cfg.get("categories", list(jl.CATEGORY_MAP.keys()))
    enrich = not cfg.get("no_enrich", False)
    scroll_rounds = cfg.get("scroll_rounds", 0)
    category_delay = cfg.get("category_delay", 3.0)
    detail_delay = cfg.get("detail_delay", 2.0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(categories)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        ctx = browser.new_context(
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900},
            locale="en-US",
        )
        page = ctx.new_page()

        for ci, slug in enumerate(categories):
            if job["_cancel"].is_set():
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                browser.close()
                return

            display = slug
            p["current_phase"] = display
            _log(job, f"joyland [{ci+1}/{len(categories)}] {display}")

            try:
                cards = jl.scrape_category(page, slug, enrich=enrich,
                                           scroll_rounds=scroll_rounds,
                                           detail_delay=detail_delay)
            except Exception as e:
                p["errors"].append(f"{display}: {e}")
                p["phases_done"] = ci + 1
                continue

            p["bots_scraped"] += len(cards)
            _push_cards(job, cards, "joyland")
            p["phases_done"] = ci + 1
            _log(job, f"  → {len(cards)} bots pushed")

            if ci < len(categories) - 1 and category_delay > 0:
                time.sleep(category_delay)

        browser.close()

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"joyland done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _talkie_worker(job: dict):
    cfg = job["config"]
    tab_delay = cfg.get("tab_delay", 3.0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]

    session = tk._make_session()
    labels = tk.scrape_for_you(session)
    if not labels:
        job["status"] = "failed"
        job["error"] = "无法获取 talkie tab 列表"
        job["finished_at"] = _now()
        return

    featured_bots = []
    requested_tabs = cfg.get("tabs", None)
    if requested_tabs:
        labels = [l for l in labels if l["labelName"] in requested_tabs]
        if not labels:
            job["status"] = "failed"
            job["error"] = f"未找到指定 tab: {requested_tabs}"
            job["finished_at"] = _now()
            return

    p["phases_total"] = len(labels)

    for ti, lab in enumerate(labels):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        label_id = lab["labelId"]
        label_name = lab["labelName"]
        p["current_phase"] = label_name
        _log(job, f"talkie [{ti+1}/{len(labels)}] tab={label_name}")

        try:
            if isinstance(label_id, str):
                bots = tk.scrape_tab_api(session, label_id, label_name)
            else:
                bots = tk.scrape_tab_ssr(session, label_id, label_name)
        except Exception as e:
            p["errors"].append(f"{label_name}: {e}")
            p["phases_done"] = ti + 1
            continue

        p["bots_scraped"] += len(bots)
        _push_cards(job, bots, "talkie")
        p["phases_done"] = ti + 1
        _log(job, f"  → {len(bots)} bots pushed")

        if ti < len(labels) - 1 and tab_delay > 0:
            time.sleep(tab_delay)

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"talkie done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _spicychat_worker(job: dict):
    cfg = job["config"]
    tags = cfg.get("tags", sc.TAG_LIST)
    pages_per_tag = cfg.get("pages", 0)
    tag_delay = cfg.get("tag_delay", 1.0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(tags)

    session = sc._make_session()

    for ti, tag in enumerate(tags):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = tag
        _log(job, f"spicychat [{ti+1}/{len(tags)}] tag={tag}")

        try:
            bots = sc.scrape_tag(tag, session=session, pages=pages_per_tag)
        except Exception as e:
            p["errors"].append(f"{tag}: {e}")
            p["phases_done"] = ti + 1
            continue

        p["bots_scraped"] += len(bots)
        _push_cards(job, bots, "spicychat")
        p["phases_done"] = ti + 1
        _log(job, f"  → {len(bots)} bots pushed")

        if ti < len(tags) - 1 and tag_delay > 0:
            time.sleep(tag_delay)

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"spicychat done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")


def _crushon_worker(job: dict):
    cfg = job["config"]
    tags = cfg.get("tags", cr.TAG_LIST)
    pages_per_tag = cfg.get("pages", 0)
    tag_delay = cfg.get("tag_delay", 1.0)
    sort_tag = cfg.get("sort", "recent-hits")
    no_greeting = cfg.get("no_greeting", False)
    greeting_delay = cfg.get("greeting_delay", 0.3)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(tags)

    session = cr._make_session()

    for ti, tag in enumerate(tags):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = tag
        _log(job, f"crushon [{ti+1}/{len(tags)}] tag={tag}")

        try:
            bots = cr.scrape_tag(tag, session=session, pages=pages_per_tag,
                                 sort_tag=sort_tag, no_greeting=no_greeting,
                                 greeting_delay=greeting_delay)
        except Exception as e:
            p["errors"].append(f"{tag}: {e}")
            p["phases_done"] = ti + 1
            continue

        p["bots_scraped"] += len(bots)
        _push_cards(job, bots, "crushon")
        p["phases_done"] = ti + 1
        _log(job, f"  → {len(bots)} bots pushed")

        if ti < len(tags) - 1 and tag_delay > 0:
            time.sleep(tag_delay)

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"crushon done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _rolechar_worker(job: dict):
    cfg = job["config"]
    mode = cfg.get("mode", "sfw")
    no_greeting = cfg.get("no_greeting", False)
    greeting_delay = cfg.get("greeting_delay", 0.3)
    sort = cfg.get("sort", "trending")

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = 1
    p["current_phase"] = f"rolechar ({mode})"

    _log(job, f"rolechar mode={mode} greeting={'off' if no_greeting else 'on'}")

    try:
        bots = rc.scrape_all(mode=mode, sort=sort,
                             no_greeting=no_greeting,
                             greeting_delay=greeting_delay)
    except Exception as e:
        job["status"] = "failed"
        job["error"] = str(e)
        job["finished_at"] = _now()
        return

    if job["_cancel"].is_set():
        job["status"] = "cancelled"
        job["finished_at"] = _now()
        return

    p["bots_scraped"] = len(bots)
    _push_cards(job, bots, "rolechar")
    p["phases_done"] = 1
    _log(job, f"  → {len(bots)} bots pushed")

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"rolechar done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _privee_worker(job: dict):
    cfg = job["config"]
    mode = cfg.get("mode", "sfw")

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = 1
    p["current_phase"] = f"privee ({mode})"

    _log(job, f"privee mode={mode}")

    try:
        bots = pv.scrape_all(mode=mode)
    except Exception as e:
        job["status"] = "failed"
        job["error"] = str(e)
        job["finished_at"] = _now()
        return

    if job["_cancel"].is_set():
        job["status"] = "cancelled"
        job["finished_at"] = _now()
        return

    p["bots_scraped"] = len(bots)
    _push_cards(job, bots, "privee")
    p["phases_done"] = 1
    _log(job, f"  → {len(bots)} bots pushed")

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"privee done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _seaart_worker(job: dict):
    cfg = job["config"]
    keyword = cfg.get("keyword", "")
    max_pages = cfg.get("pages", 0)
    no_greeting = cfg.get("no_greeting", False)
    greeting_delay = cfg.get("greeting_delay", 0.3)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = 1
    p["current_phase"] = f"seaart keyword={keyword}"

    _log(job, f"seaart keyword={keyword} pages={'all' if not max_pages else max_pages}"
              f" greeting={'off' if no_greeting else 'on'}")

    session = sa._make_session()

    def _on_batch(batch):
        if job["_cancel"].is_set():
            return
        p["bots_scraped"] += len(batch)
        _push_cards(job, batch, "seaart")

    try:
        sa.scrape_all(keyword=keyword, session=session, max_pages=max_pages,
                      no_greeting=no_greeting, greeting_delay=greeting_delay,
                      on_batch=_on_batch)
    except Exception as e:
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
        else:
            job["status"] = "failed"
            job["error"] = str(e)
        job["finished_at"] = _now()
        return

    p["phases_done"] = 1
    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"seaart done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _characterai_worker(job: dict):
    cfg = job["config"]
    cookie = cfg.get("cookie", "")
    mode = cfg.get("mode", "curated")

    if not cookie:
        job["status"] = "failed"
        job["error"] = "需要 cookie 字段（web-next-auth 值）"
        job["finished_at"] = _now()
        return

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]

    session = cai._make_session(cookie)

    if mode == "curated":
        p["phases_total"] = 1
        p["current_phase"] = "characterai mode=curated"

        def _on_batch(batch):
            if job["_cancel"].is_set():
                return
            p["bots_scraped"] += len(batch)
            _push_cards(job, batch, "characterai")

        try:
            cai.scrape_curated(session, on_batch=_on_batch)
        except Exception as e:
            job["status"] = "failed"
            job["error"] = str(e)
            job["finished_at"] = _now()
            return

        p["phases_done"] = 1
    else:
        queries = cfg.get("queries", cfg.get("query", ""))
        if isinstance(queries, str):
            queries = [q.strip() for q in queries.split(",") if q.strip()]
        if not queries:
            queries = cai.SEARCH_QUERIES

        max_pages = cfg.get("pages", 0)
        page_delay = cfg.get("page_delay", 0.3)
        query_delay = cfg.get("query_delay", 1.0)

        p["phases_total"] = len(queries)
        _log(job, f"characterai mode=search queries={len(queries)} pages={max_pages}")

        for qi, query in enumerate(queries):
            if job["_cancel"].is_set():
                break

            p["current_phase"] = query
            _log(job, f"  [{qi+1}/{len(queries)}] query={query}")

            def _query_batch(batch):
                pass

            try:
                bots = cai.scrape_search(session, query, max_pages=max_pages,
                                         page_delay=page_delay)
                p["bots_scraped"] += len(bots)
                _push_cards(job, bots, "characterai")
                _log(job, f"  [{qi+1}/{len(queries)}] query={query} total={len(bots)}")
            except Exception as e:
                p["errors"].append(f"{query}: {e}")

            p["phases_done"] = qi + 1
            if qi < len(queries) - 1 and query_delay > 0:
                time.sleep(query_delay)

    if job["_cancel"].is_set():
        job["status"] = "cancelled"
    else:
        job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"characterai done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _emochi_worker(job: dict):
    cfg = job["config"]
    tags = cfg.get("tags", em.TAG_LIST)
    rounds_per_tag = cfg.get("rounds", 100) or 100
    tag_delay = cfg.get("tag_delay", 2.0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(tags)

    session = em._make_session()

    for ti, tag in enumerate(tags):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = tag
        _log(job, f"emochi [{ti+1}/{len(tags)}] tag={tag}")

        try:
            bots = em.scrape_tag(tag, session=session, max_pages=rounds_per_tag)
        except Exception as e:
            p["errors"].append(f"{tag}: {e}")
            p["phases_done"] = ti + 1
            continue

        p["bots_scraped"] += len(bots)
        _push_cards(job, bots, "emochi")
        p["phases_done"] = ti + 1
        _log(job, f"  → {len(bots)} bots pushed")

        if ti < len(tags) - 1 and tag_delay > 0:
            time.sleep(tag_delay)

    job["status"] = "completed"
    job["finished_at"] = _now()
    _log(job, f"emochi done: scraped={p['bots_scraped']} pushed={p['bots_pushed']}"
              f" +{p['push_added']} ~{p['push_updated']} fail={p['push_failed']}")
    _post_job_hook(job)


def _reddit_worker(job: dict):
    cfg = job["config"]
    keywords = cfg.get("keywords", DEFAULT_BRANDS)
    subreddits = cfg.get("subreddits", AI_CHARACTER_SUBREDDITS)
    sort = cfg.get("sort", "new")
    time_filter = cfg.get("time_filter", "week")
    limit = cfg.get("limit", 0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(keywords)

    client = RedditClient(delay=cfg.get("delay", 1.5))
    all_results = {}

    for ki, kw in enumerate(keywords):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = kw
        _log(job, f"reddit [{ki+1}/{len(keywords)}] keyword={kw}")

        seen_ids = set()
        kw_posts = []
        for sub in subreddits:
            try:
                posts = client.search(sub, kw, sort=sort, time_filter=time_filter, limit=limit)
                for post in posts:
                    if post["id"] not in seen_ids:
                        seen_ids.add(post["id"])
                        kw_posts.append(post)
            except Exception as e:
                p["errors"].append(f"search {kw}: {e}")

        all_results[kw] = kw_posts
        p["phases_done"] = ki + 1
        p["bots_scraped"] += len(kw_posts)
        _log(job, f"  → {len(kw_posts)} posts")

    filepath = save_results(all_results)
    _log(job, f"save: {filepath}")

    job["status"] = "completed"
    job["finished_at"] = _now()
    total = sum(len(v) for v in all_results.values())
    _log(job, f"reddit done: {len(keywords)} keywords, {total} posts total")


def _reddit_subreddit_worker(job: dict):
    cfg = job["config"]
    subreddits = cfg.get("subreddits", AI_CHARACTER_SUBREDDITS)
    sort = cfg.get("sort", "new")
    time_filter = cfg.get("time_filter", "week")
    limit = cfg.get("limit", 0)

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(subreddits)

    client = RedditClient(delay=cfg.get("delay", 1.5))
    all_results = {}

    for si, sub in enumerate(subreddits):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        p["current_phase"] = f"r/{sub}"
        _log(job, f"reddit [{si+1}/{len(subreddits)}] r/{sub}")

        try:
            posts = client.subreddit_posts(sub, sort=sort, time_filter=time_filter, limit=limit)
        except Exception as e:
            p["errors"].append(f"{sub}: {e}")
            p["phases_done"] = si + 1
            continue

        all_results[sub] = posts
        p["phases_done"] = si + 1
        p["bots_scraped"] += len(posts)
        _log(job, f"  → {len(posts)} posts")

    filepath = save_results(all_results, subreddit=True)
    _log(job, f"save: {filepath}")

    job["status"] = "completed"
    job["finished_at"] = _now()
    total = sum(len(v) for v in all_results.values())
    _log(job, f"reddit subreddit done: {len(subreddits)} subs, {total} posts total")


def _producthunt_worker(job: dict):
    import json as _json

    cfg = job["config"]
    token = cfg.get("token", os.environ.get("PH_TOKEN", ""))
    weeks = cfg.get("weeks", 0)
    topics = cfg.get("topics", ph.AI_TOPIC_SLUGS)
    keyword_filter = not cfg.get("no_filter", False)

    if not token:
        job["status"] = "failed"
        job["error"] = ("需要 ProductHunt API token。在 "
                        "https://www.producthunt.com/v2/oauth/applications "
                        "创建应用获取 Developer Token，通过 PH_TOKEN 环境变量或请求体 token 字段传入")
        job["finished_at"] = _now()
        return

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = (weeks or 1) * len(topics)

    session = ph._make_session(token)
    now = datetime.now(timezone.utc)
    out_dir = cfg.get("output_dir", "producthub/data")
    os.makedirs(out_dir, exist_ok=True)

    all_products = {}
    phase_idx = 0

    for w in range(weeks or 1):
        week_end = now - datetime.timedelta(days=7 * w)
        week_start = week_end - datetime.timedelta(days=7)
        label = f"{week_start.strftime('%Y-%m-%d')}_{week_end.strftime('%Y-%m-%d')}"
        after_str = week_start.isoformat()
        before_str = week_end.isoformat()

        for slug in topics:
            if job["_cancel"].is_set():
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                return

            p["current_phase"] = f"week {label} / {slug}"
            _log(job, f"producthunt [week {label}, topic={slug}]")

            seen = set()
            try:
                posts = ph.fetch_posts_by_topic(session, slug, after=after_str, before=before_str)
            except Exception as e:
                p["errors"].append(f"{slug}: {e}")
                p["phases_done"] = phase_idx + 1
                phase_idx += 1
                continue

            for post in posts:
                if post["id"] not in seen:
                    seen.add(post["id"])

            p["phases_done"] = phase_idx + 1
            p["bots_scraped"] += len(posts)
            _log(job, f"  → {len(posts)} posts")
            time.sleep(0.3)
            phase_idx += 1

        week_posts = list(all_products.values()) if all_products else posts
        if keyword_filter:
            week_posts = [x for x in week_posts if ph._matches_keywords(x)]
        week_posts.sort(key=lambda x: x.get("votes_count", 0), reverse=True)

        path = os.path.join(out_dir, f"ph_ai_character_{label}.json")
        with open(path, "w", encoding="utf-8") as f:
            _json.dump(week_posts, f, ensure_ascii=False, indent=2)

        p["result_file"] = path
        _log(job, f"  week {label} products → {path}")

    job["status"] = "completed"
    job["finished_at"] = _now()
    total = sum(len(v) for v in all_products.values()) if all_products else p["bots_scraped"]
    _log(job, f"producthunt done: {weeks or 1} week(s), {total} AI character products")


def _website_info_worker(job: dict):
    import json as _json

    cfg = job["config"]
    urls = cfg.get("urls", cfg.get("url", []))
    if isinstance(urls, str):
        urls = [urls]

    job["status"] = "running"
    job["started_at"] = _now()
    p = job["progress"]
    p["phases_total"] = len(urls)

    results = []
    out_dir = cfg.get("output_dir", "website_short/output")
    os.makedirs(out_dir, exist_ok=True)

    for ui, url in enumerate(urls):
        if job["_cancel"].is_set():
            job["status"] = "cancelled"
            job["finished_at"] = _now()
            return

        if not url.startswith("http"):
            url = "https://" + url

        p["current_phase"] = url
        _log(job, f"website [{ui+1}/{len(urls)}] {url}")

        try:
            info = _ws_scrape(url)
            p["bots_scraped"] += 1
            results.append(info)
        except Exception as e:
            p["errors"].append(f"{url}: {e}")
            results.append({"url": url, "error": str(e)})

        p["phases_done"] = ui + 1

    job["_results"] = results

    domain = "unknown"
    if urls:
        domain = urls[0].replace("https://", "").replace("http://", "").split("/")[0]

    path = os.path.join(out_dir, f"{domain.replace('.', '_')}.json")
    if len(urls) > 1:
        path = os.path.join(out_dir, f"batch_{job['id']}.json")

    with open(path, "w", encoding="utf-8") as f:
        _json.dump(results, f, ensure_ascii=False, indent=2)

    p["result_file"] = path
    _log(job, f"  → saved to {path}")

    job["status"] = "completed"
    job["finished_at"] = _now()
    succeeded = sum(1 for r in results if "error" not in r)
    _log(job, f"website done: {len(urls)} URL(s), {succeeded} succeeded, {len(urls)-succeeded} failed")


# ── Routes ────────────────────────────────────────────────────────────

@app.route("/health")
def health():
    running = sum(1 for j in _jobs.values() if j["status"] == "running")
    return jsonify({"ok": True, "service": "golden-heart", "running_jobs": running})


@app.route("/scrapers")
def scrapers():
    return jsonify({
        "polybuzz": {"tags": list(pb.TAG_MAP.keys())},
        "joyland": {"categories": list(jl.CATEGORY_MAP.keys())},
        "talkie": {"note": "tabs are dynamic, call POST /scrape/talkie/all to discover"},
        "emochi": {"tags": em.TAG_LIST},
        "spicychat": {"tags": sc.TAG_LIST},
        "crushon": {"tags": cr.TAG_LIST},
        "rolechar": {"note": "small site (~200 bots), no tag filter needed, modes: sfw/nsfw/all"},
        "privee": {"note": "~1500+ bots from GitHub JSON, modes: sfw/nsfw/all, greeting included"},
        "seaart": {"note": "~6000+ characters, keyword search supported, greeting from detail API"},
        "characterai": {
            "note": "需要 cookie (web-next-auth). curated ~500 chars, search 可达数千",
            "modes": ["curated", "search"],
            "default_search_queries": cai.SEARCH_QUERIES,
        },
        "website": {
            "note": "抓取任意网站的产品定位和介绍信息",
            "endpoint": "POST /scrape/website/info",
            "params": {"urls": "网站 URL 列表（或 url 单个字符串）", "output_dir": "输出目录（默认 website_short/output）"},
        },
        "reddit": {
            "default_brands": DEFAULT_BRANDS,
            "default_subreddits": AI_CHARACTER_SUBREDDITS,
        },
        "producthunt": {
            "note": "需要 PH_TOKEN 环境变量或请求体 token 字段（免费获取 https://www.producthunt.com/v2/oauth/applications）",
            "default_topics": ph.AI_TOPIC_SLUGS,
            "endpoint": "POST /scrape/producthunt/weekly",
            "params": {
                "token": "PH developer token (或通过 PH_TOKEN 环境变量)",
                "weeks": "抓取过去 N 周 (默认 1)",
                "topics": "PH topic slug 列表 (默认 AI 相关话题)",
                "no_filter": "跳过 AI character 关键词过滤 (默认 false)",
            },
        },
    })


# ── Polybuzz ──────────────────────────────────────────────────────────
@app.route("/scrape/polybuzz/all", methods=["POST"])
def pb_all():
    body = request.get_json() or {}
    body.setdefault("tags", list(pb.TAG_MAP.keys()))
    job = _make_job("polybuzz", body)
    threading.Thread(target=_polybuzz_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(body["tags"])})


@app.route("/scrape/polybuzz/tag", methods=["POST"])
def pb_tag():
    body = request.get_json() or {}
    tags = body.get("tags") or body.get("tag")
    if not tags:
        return jsonify({"ok": False, "error": "需要 tags 或 tag 字段"}), 400
    if isinstance(tags, str):
        tags = [tags]
    body["tags"] = tags
    job = _make_job("polybuzz", body)
    threading.Thread(target=_polybuzz_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Joyland ───────────────────────────────────────────────────────────
@app.route("/scrape/joyland/all", methods=["POST"])
def jl_all():
    body = request.get_json() or {}
    body.setdefault("categories", list(jl.CATEGORY_MAP.keys()))
    job = _make_job("joyland", body)
    threading.Thread(target=_joyland_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(body["categories"])})


@app.route("/scrape/joyland/category", methods=["POST"])
def jl_cat():
    body = request.get_json() or {}
    cats = body.get("categories") or body.get("category")
    if not cats:
        return jsonify({"ok": False, "error": "需要 categories 或 category 字段"}), 400
    if isinstance(cats, str):
        cats = [cats]
    body["categories"] = cats
    job = _make_job("joyland", body)
    threading.Thread(target=_joyland_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Talkie ────────────────────────────────────────────────────────────
@app.route("/scrape/talkie/all", methods=["POST"])
def tk_all():
    body = request.get_json() or {}
    job = _make_job("talkie", body)
    threading.Thread(target=_talkie_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


@app.route("/scrape/talkie/tab", methods=["POST"])
def tk_tab():
    body = request.get_json() or {}
    tabs = body.get("tabs") or body.get("tab")
    if not tabs:
        return jsonify({"ok": False, "error": "需要 tabs 或 tab 字段"}), 400
    if isinstance(tabs, str):
        tabs = [tabs]
    body["tabs"] = tabs
    job = _make_job("talkie", body)
    threading.Thread(target=_talkie_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── SpicyChat ─────────────────────────────────────────────────────────
@app.route("/scrape/spicychat/all", methods=["POST"])
def sc_all():
    body = request.get_json() or {}
    body.setdefault("tags", sc.TAG_LIST)
    job = _make_job("spicychat", body)
    threading.Thread(target=_spicychat_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(body["tags"])})


@app.route("/scrape/spicychat/tag", methods=["POST"])
def sc_tag():
    body = request.get_json() or {}
    tags = body.get("tags") or body.get("tag")
    if not tags:
        return jsonify({"ok": False, "error": "需要 tags 或 tag 字段"}), 400
    if isinstance(tags, str):
        tags = [tags]
    body["tags"] = tags
    job = _make_job("spicychat", body)
    threading.Thread(target=_spicychat_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Crushon ───────────────────────────────────────────────────────────
@app.route("/scrape/crushon/all", methods=["POST"])
def cr_all():
    body = request.get_json() or {}
    body.setdefault("tags", cr.TAG_LIST)
    job = _make_job("crushon", body)
    threading.Thread(target=_crushon_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(body["tags"])})


@app.route("/scrape/crushon/tag", methods=["POST"])
def cr_tag():
    body = request.get_json() or {}
    tags = body.get("tags") or body.get("tag")
    if not tags:
        return jsonify({"ok": False, "error": "需要 tags 或 tag 字段"}), 400
    if isinstance(tags, str):
        tags = [tags]
    body["tags"] = tags
    job = _make_job("crushon", body)
    threading.Thread(target=_crushon_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Rolechar ──────────────────────────────────────────────────────────
@app.route("/scrape/rolechar/all", methods=["POST"])
def rc_all():
    body = request.get_json() or {}
    body.setdefault("mode", "sfw")
    job = _make_job("rolechar", body)
    threading.Thread(target=_rolechar_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Privee ────────────────────────────────────────────────────────────
@app.route("/scrape/privee/all", methods=["POST"])
def pv_all():
    body = request.get_json() or {}
    body.setdefault("mode", "sfw")
    job = _make_job("privee", body)
    threading.Thread(target=_privee_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── SeaArt ────────────────────────────────────────────────────────────
@app.route("/scrape/seaart/all", methods=["POST"])
def sa_all():
    body = request.get_json() or {}
    job = _make_job("seaart", body)
    threading.Thread(target=_seaart_worker, args=(job,)).start()
    return jsonify({
        "ok": True, "job_id": job["id"],
        "keyword": body.get("keyword", ""),
        "pages": body.get("pages", "all"),
        "greeting": "off" if body.get("no_greeting") else "on",
    })


# ── Character.AI ──────────────────────────────────────────────────────
@app.route("/scrape/characterai/curated", methods=["POST"])
def cai_curated():
    body = request.get_json() or {}
    body["mode"] = "curated"
    cookie = body.get("cookie")
    if not cookie:
        return jsonify({"ok": False, "error": "需要 cookie 字段（web-next-auth 值）"}), 400
    job = _make_job("characterai", body)
    threading.Thread(target=_characterai_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


@app.route("/scrape/characterai/search", methods=["POST"])
def cai_search():
    body = request.get_json() or {}
    body["mode"] = "search"
    cookie = body.get("cookie")
    if not cookie:
        return jsonify({"ok": False, "error": "需要 cookie 字段（web-next-auth 值）"}), 400
    queries = body.get("queries") or body.get("query", "")
    if isinstance(queries, str):
        queries = [q.strip() for q in queries.split(",") if q.strip()]
    if not queries:
        queries = cai.SEARCH_QUERIES
    body["queries"] = queries
    job = _make_job("characterai", body)
    threading.Thread(target=_characterai_worker, args=(job,)).start()
    return jsonify({
        "ok": True, "job_id": job["id"],
        "pages_per_query": body.get("pages", 0),
    })


# ── Emochi ────────────────────────────────────────────────────────────
@app.route("/scrape/emochi/all", methods=["POST"])
def em_all():
    body = request.get_json() or {}
    body.setdefault("tags", em.TAG_LIST)
    job = _make_job("emochi", body)
    threading.Thread(target=_emochi_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(body["tags"])})


@app.route("/scrape/emochi/tag", methods=["POST"])
def em_tag():
    body = request.get_json() or {}
    tags = body.get("tags") or body.get("tag")
    if not tags:
        return jsonify({"ok": False, "error": "需要 tags 或 tag 字段"}), 400
    if isinstance(tags, str):
        tags = [tags]
    body["tags"] = tags
    job = _make_job("emochi", body)
    threading.Thread(target=_emochi_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"]})


# ── Website Info ──────────────────────────────────────────────────────
@app.route("/scrape/website/info", methods=["POST"])
def ws_info():
    body = request.get_json() or {}
    urls = body.get("urls") or body.get("url")
    if not urls:
        return jsonify({"ok": False, "error": "需要 urls 或 url 字段（字符串或数组）"}), 400
    if isinstance(urls, str):
        urls = [urls]
    body["urls"] = urls
    job = _make_job("website", body)
    threading.Thread(target=_website_info_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(urls)})


@app.route("/jobs/<jid>/result")
def get_job_result(jid):
    """返回 job 附带的结果数据（如 website info 的抓取结果）"""
    job = _jobs.get(jid)
    if not job:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    results = job.get("_results")
    if not results:
        return jsonify({"ok": False, "error": "No result data (job may still be running or this scraper does not produce inline results)"}), 404
    return jsonify({"ok": True, "data": results})


# ── Reddit ────────────────────────────────────────────────────────────
@app.route("/scrape/reddit/search", methods=["POST"])
def reddit_search():
    body = request.get_json() or {}
    keywords = body.get("keywords") or body.get("keyword", DEFAULT_BRANDS)
    if isinstance(keywords, str):
        keywords = [k.strip() for k in keywords.split(",") if k.strip()]
    subs = body.get("subreddits") or body.get("subreddit", AI_CHARACTER_SUBREDDITS)
    if isinstance(subs, str):
        subs = [s.strip() for s in subs.split(",") if s.strip()]
    body["keywords"] = keywords
    body["subreddits"] = subs
    job = _make_job("reddit", body)
    threading.Thread(target=_reddit_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(keywords)})


# ── ProductHunt ───────────────────────────────────────────────────────
@app.route("/scrape/producthunt/weekly", methods=["POST"])
def ph_weekly():
    body = request.get_json() or {}
    token = body.get("token", os.environ.get("PH_TOKEN", ""))
    if not token:
        return jsonify({
            "ok": False,
            "error": ("需要 ProductHunt API token。在 "
                      "https://www.producthunt.com/v2/oauth/applications "
                      "创建应用获取 Developer Token，通过 PH_TOKEN 环境变量或请求体 token 字段传入"),
        }), 400
    topics = body.get("topics", ph.AI_TOPIC_SLUGS)
    weeks = body.get("weeks", 0)
    body["token"] = token
    body["topics"] = topics
    body["weeks"] = weeks
    job = _make_job("producthunt", body)
    threading.Thread(target=_producthunt_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": (weeks or 1) * len(topics)})


@app.route("/scrape/reddit/subreddit", methods=["POST"])
def reddit_subreddit():
    body = request.get_json() or {}
    subs = body.get("subreddits") or body.get("subreddit", AI_CHARACTER_SUBREDDITS)
    if isinstance(subs, str):
        subs = [s.strip() for s in subs.split(",") if s.strip()]
    body["subreddits"] = subs
    job = _make_job("reddit", body)
    threading.Thread(target=_reddit_subreddit_worker, args=(job,)).start()
    return jsonify({"ok": True, "job_id": job["id"], "phases": len(subs)})


# ── Job management ───────────────────────────────────────────────────
@app.route("/jobs")
def list_jobs():
    with _lock:
        return jsonify([_pub(j) for j in _jobs.values()])


@app.route("/jobs/<jid>")
def get_job(jid):
    job = _jobs.get(jid)
    if not job:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    return jsonify(_pub(job))


@app.route("/jobs/<jid>/cancel", methods=["POST"])
def cancel_job(jid):
    job = _jobs.get(jid)
    if not job:
        return jsonify({"ok": False, "error": "Job not found"}), 404
    if job["status"] != "running":
        return jsonify({"ok": False, "error": f"Job already {job['status']}"}), 400
    job["_cancel"].set()
    return jsonify({"ok": True})


# ── Main ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    port = DEFAULT_PORT
    if "--port" in sys.argv:
        port = int(sys.argv[sys.argv.index("--port") + 1])
    print("Golden Heart Scraper Service")
    print(f"  Port   : {port}")
    print(f"  Push to: {OPENCLAW_URL}")
    app.run(host="0.0.0.0", port=port, debug=False)
