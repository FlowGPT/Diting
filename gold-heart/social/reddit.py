#!/usr/bin/env python3
"""
Reddit 竞品舆情监控

通过 Reddit 公开 JSON API 搜索竞品品牌词、抓取相关子版块最新帖子。
支持增量拉取（基于上次抓取时间戳），适合定期调度。

Usage:
  # 搜索品牌词
  python social/reddit.py search --keywords "character.ai,talkie,janitor ai"

  # 搜索指定子版块
  python social/reddit.py subreddit --name CharacterAI --sort new

  # 定期监控（每小时）
  python social/reddit.py monitor --keywords "character.ai,talkie" --interval 3600

  # 获取 OAuth refresh_token（可选，提高速率限制）
  python social/reddit.py auth

环境变量（可选）:
  REDDIT_CLIENT_ID      Reddit App client_id
  REDDIT_CLIENT_SECRET  Reddit App client_secret
  REDDIT_REFRESH_TOKEN  OAuth refresh_token（用 auth 子命令获取）

若不配置 OAuth，默认使用公开 JSON 接口（~10 req/min）。
配置 OAuth 后自动切换 OAuth 模式（60 req/min）。
"""

import argparse
import http.server
import json
import os
import sys
import threading
import time
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests

# ---------------------------------------------------------------------------
# 默认配置
# ---------------------------------------------------------------------------

USER_AGENT = "golden-heart-scraper/1.0 (competitive intelligence)"
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "social_output" / "reddit"
STATE_FILE = OUTPUT_DIR / ".fetch_state.json"

AI_CHARACTER_SUBREDDITS = [
    "CharacterAI",
    "CharacterAIrunaways",
    "JanitorAI_Official",
    "talkie",
    "CrushonAI",
    "ChaiApp",
    "SillyTavern",
    "NovelAi",
    "KoboldAI",
    "AIDungeon",
]

DEFAULT_BRANDS = [
    "character.ai",
    "talkie",
    "janitor ai",
    "crushon ai",
    "chai app",
    "spicychat",
    "candy.ai",
    "moemate",
    "poe ai",
    "polybuzz",
    "joyland",
    "emochi",
]


# ---------------------------------------------------------------------------
# RedditClient
# ---------------------------------------------------------------------------

class RedditClient:
    """Reddit API 客户端，优先使用 OAuth，回退到公开 .json 接口。"""

    BASE = "https://www.reddit.com"
    OAUTH_BASE = "https://oauth.reddit.com"

    def __init__(
        self,
        client_id: str = "",
        client_secret: str = "",
        refresh_token: str = "",
        user_agent: str = USER_AGENT,
        request_delay: float = 1.5,
    ):
        self.client_id = client_id or os.environ.get("REDDIT_CLIENT_ID", "")
        self.client_secret = client_secret or os.environ.get("REDDIT_CLIENT_SECRET", "")
        self.refresh_token = refresh_token or os.environ.get("REDDIT_REFRESH_TOKEN", "")
        self.user_agent = user_agent
        self.request_delay = request_delay

        self._session = requests.Session()
        self._session.headers["User-Agent"] = self.user_agent

        self._access_token: str = ""
        self._token_expires: float = 0
        self._last_request: float = 0
        self._use_oauth = False

        if self.client_id and self.client_secret:
            try:
                self._refresh_access_token()
                self._use_oauth = True
            except Exception:
                pass

    # ---- OAuth ----

    def _refresh_access_token(self):
        data = {"grant_type": "client_credentials"}
        if self.refresh_token:
            data = {
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
            }

        resp = requests.post(
            f"{self.BASE}/api/v1/access_token",
            auth=(self.client_id, self.client_secret),
            data=data,
            headers={"User-Agent": self.user_agent},
            timeout=15,
        )
        resp.raise_for_status()
        body = resp.json()
        if "access_token" not in body:
            raise ValueError(f"OAuth failed: {body}")

        self._access_token = body["access_token"]
        self._token_expires = time.time() + body.get("expires_in", 3600) - 60

    def _ensure_token(self):
        if self._use_oauth and time.time() >= self._token_expires:
            self._refresh_access_token()

    # ---- HTTP ----

    def _throttle(self):
        elapsed = time.time() - self._last_request
        if elapsed < self.request_delay:
            time.sleep(self.request_delay - elapsed)
        self._last_request = time.time()

    def _get(self, path: str, params: dict | None = None) -> dict:
        self._throttle()

        if self._use_oauth:
            self._ensure_token()
            url = f"{self.OAUTH_BASE}{path}"
            headers = {
                "Authorization": f"Bearer {self._access_token}",
                "User-Agent": self.user_agent,
            }
        else:
            url = f"{self.BASE}{path}.json"
            headers = {"User-Agent": self.user_agent}

        resp = self._session.get(url, params=params, headers=headers, timeout=30)
        if resp.status_code == 404:
            return {"data": {"children": [], "after": None}}
        resp.raise_for_status()
        return resp.json()

    # ---- Post normalization ----

    @staticmethod
    def _normalize_post(raw: dict) -> dict:
        d = raw.get("data", raw)
        return {
            "id": d.get("id", ""),
            "fullname": d.get("name", ""),
            "title": d.get("title", ""),
            "selftext": d.get("selftext", ""),
            "author": d.get("author", ""),
            "subreddit": d.get("subreddit", ""),
            "score": d.get("score", 0),
            "upvote_ratio": d.get("upvote_ratio", 0),
            "num_comments": d.get("num_comments", 0),
            "url": d.get("url", ""),
            "permalink": f"https://www.reddit.com{d['permalink']}" if d.get("permalink") else "",
            "flair": d.get("link_flair_text", ""),
            "is_self": d.get("is_self", True),
            "over_18": d.get("over_18", False),
            "created_utc": d.get("created_utc", d.get("created", 0)),
            "created_at": "",
        }

    @staticmethod
    def _enrich_timestamp(post: dict) -> dict:
        ts = post.get("created_utc", 0)
        if ts:
            post["created_at"] = datetime.fromtimestamp(
                ts, tz=timezone.utc
            ).strftime("%Y-%m-%d %H:%M:%S UTC")
        return post

    def _parse_listing(self, data: dict) -> tuple[list[dict], str | None]:
        children = data.get("data", {}).get("children", [])
        after = data.get("data", {}).get("after")
        posts = [self._enrich_timestamp(self._normalize_post(c)) for c in children]
        return posts, after

    # ---- Public API ----

    def search(
        self,
        query: str,
        subreddit: str = "",
        sort: str = "new",
        time_filter: str = "week",
        limit: int = 100,
        after_utc: float = 0,
    ) -> list[dict]:
        """
        搜索帖子。

        Args:
            query: 搜索词
            subreddit: 限制在某个子版块（空=全站）
            sort: new / relevance / hot / top / comments
            time_filter: hour / day / week / month / year / all
            limit: 最多返回条数（Reddit 单页上限 100，自动翻页）
            after_utc: 只返回此 UTC 时间戳之后的帖子（增量拉取）
        """
        path = f"/r/{subreddit}/search" if subreddit else "/search"
        params = {
            "q": query,
            "sort": sort,
            "t": time_filter,
            "limit": min(limit, 100),
            "restrict_sr": "on" if subreddit else "off",
        }

        all_posts: list[dict] = []
        after_cursor: str | None = None
        fetched = 0

        while fetched < limit:
            if after_cursor:
                params["after"] = after_cursor
            params["limit"] = min(100, limit - fetched)

            data = self._get(path, params)
            posts, after_cursor = self._parse_listing(data)

            if after_utc:
                posts = [p for p in posts if p["created_utc"] > after_utc]

            all_posts.extend(posts)
            fetched += len(posts)

            if not after_cursor or not posts:
                break

        return all_posts

    def subreddit_posts(
        self,
        subreddit: str,
        sort: str = "new",
        time_filter: str = "week",
        limit: int = 100,
        after_utc: float = 0,
    ) -> list[dict]:
        """获取子版块帖子列表。找不到子版块时返回空列表。"""
        path = f"/r/{subreddit}/{sort}"
        params = {"limit": min(limit, 100), "t": time_filter}

        all_posts: list[dict] = []
        after_cursor: str | None = None
        fetched = 0

        while fetched < limit:
            if after_cursor:
                params["after"] = after_cursor
            params["limit"] = min(100, limit - fetched)

            data = self._get(path, params)
            posts, after_cursor = self._parse_listing(data)

            if after_utc:
                posts = [p for p in posts if p["created_utc"] > after_utc]

            all_posts.extend(posts)
            fetched += len(posts)

            if not after_cursor or not posts:
                break

        return all_posts

    def search_brands(
        self,
        keywords: list[str],
        subreddits: list[str] | None = None,
        sort: str = "new",
        time_filter: str = "week",
        limit_per_keyword: int = 50,
        after_utc: float = 0,
    ) -> dict[str, list[dict]]:
        """
        批量搜索多个品牌词。

        Args:
            keywords: 品牌词列表
            subreddits: 限制在这些子版块（None=全站）
            sort: 排序方式
            time_filter: 时间范围
            limit_per_keyword: 每个关键词最多返回条数
            after_utc: 增量时间戳

        Returns:
            {keyword: [posts]}
        """
        results: dict[str, list[dict]] = {}
        total = len(keywords)

        for idx, kw in enumerate(keywords, 1):
            print(f"  [{idx}/{total}] 搜索: {kw}", flush=True)
            seen_ids: set[str] = set()
            kw_posts: list[dict] = []

            if subreddits:
                for sub in subreddits:
                    posts = self.search(
                        query=kw, subreddit=sub, sort=sort,
                        time_filter=time_filter,
                        limit=limit_per_keyword, after_utc=after_utc,
                    )
                    for p in posts:
                        if p["id"] not in seen_ids:
                            seen_ids.add(p["id"])
                            kw_posts.append(p)
            else:
                kw_posts = self.search(
                    query=kw, sort=sort, time_filter=time_filter,
                    limit=limit_per_keyword, after_utc=after_utc,
                )

            results[kw] = kw_posts
            print(f"    → {len(kw_posts)} 条帖子", flush=True)

        return results


# ---------------------------------------------------------------------------
# 增量状态管理
# ---------------------------------------------------------------------------

def _load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text("utf-8"))
    return {}


def _save_state(state: dict):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), "utf-8")


def _state_key(keyword: str, subreddit: str = "") -> str:
    return f"{keyword}||{subreddit}" if subreddit else keyword


# ---------------------------------------------------------------------------
# 结果输出
# ---------------------------------------------------------------------------

def save_results(
    results: dict[str, list[dict]],
    output_dir: Path | None = None,
    tag: str = "",
):
    out = output_dir or OUTPUT_DIR
    out.mkdir(parents=True, exist_ok=True)

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = f"_{tag}" if tag else ""
    filepath = out / f"reddit_search_{ts}{suffix}.json"

    payload = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "summary": {kw: len(posts) for kw, posts in results.items()},
        "total_posts": sum(len(p) for p in results.values()),
        "results": results,
    }

    filepath.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    print(f"\n[+] 结果已保存: {filepath}")
    return filepath


def print_summary(results: dict[str, list[dict]]):
    total = sum(len(p) for p in results.values())
    print(f"\n{'=' * 70}")
    print(f"搜索结果汇总  |  共 {total} 条帖子")
    print(f"{'=' * 70}")

    for kw, posts in results.items():
        print(f"\n▸ {kw} ({len(posts)} 条)")
        for p in posts[:5]:
            score = f"↑{p['score']}"
            comments = f"💬{p['num_comments']}"
            sub = f"r/{p['subreddit']}"
            title = p["title"][:70]
            if len(p["title"]) > 70:
                title += "..."
            print(f"  {score:>6} {comments:>5}  [{sub:<25}] {title}")
            print(f"         {p.get('created_at', '')}  {p['permalink']}")
        if len(posts) > 5:
            print(f"  ... 还有 {len(posts) - 5} 条")


# ---------------------------------------------------------------------------
# OAuth 交互流程（获取 refresh_token）
# ---------------------------------------------------------------------------

def run_oauth_flow(client_id: str, client_secret: str):
    """交互式 OAuth 获取 refresh_token。"""
    redirect_uri = "http://localhost:8765/callback"
    scopes = "read,identity,history,mysubreddits"
    state_token = str(uuid.uuid4())
    auth_code = None

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            nonlocal auth_code
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)

            if "code" in params:
                if params.get("state", [None])[0] != state_token:
                    self.send_response(400)
                    self.end_headers()
                    self.wfile.write(b"State mismatch!")
                    return
                auth_code = params["code"][0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("授权成功！可以关闭此页面。".encode("utf-8"))
            elif "error" in params:
                self.send_response(400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"授权失败: {params['error'][0]}".encode("utf-8"))
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):
            pass

    auth_url = (
        f"https://www.reddit.com/api/v1/authorize?"
        f"client_id={client_id}&"
        f"response_type=code&"
        f"state={state_token}&"
        f"redirect_uri={urllib.parse.quote(redirect_uri)}&"
        f"duration=permanent&"
        f"scope={scopes}"
    )

    server = http.server.HTTPServer(("0.0.0.0", 8765), CallbackHandler)
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    print("=" * 60)
    print("Reddit OAuth2 - 获取 refresh_token")
    print("=" * 60)
    print()
    print("1. 在 https://www.reddit.com/prefs/apps 创建一个 app")
    print("   类型选 'web app'，redirect uri 填: http://localhost:8765/callback")
    print()
    print("2. 在浏览器中打开以下链接并授权：")
    print()
    print(auth_url)
    print()
    print("等待回调中... (Ctrl+C 退出)")

    try:
        while auth_code is None:
            server_thread.join(timeout=1)
    except KeyboardInterrupt:
        print("\n已取消。")
        server.shutdown()
        sys.exit(1)

    server.shutdown()

    print("正在换取 token...")
    resp = requests.post(
        "https://www.reddit.com/api/v1/access_token",
        auth=(client_id, client_secret),
        data={
            "grant_type": "authorization_code",
            "code": auth_code,
            "redirect_uri": redirect_uri,
        },
        headers={"User-Agent": USER_AGENT},
    )
    tokens = resp.json()

    if "error" in tokens:
        print(f"\n获取 token 失败: {tokens}")
        sys.exit(1)

    print()
    print("=" * 60)
    print("成功！token 信息：")
    print("=" * 60)
    print(f"access_token:  {tokens.get('access_token')}")
    print(f"refresh_token: {tokens.get('refresh_token')}")
    print(f"expires_in:    {tokens.get('expires_in')}s")
    print(f"scope:         {tokens.get('scope')}")
    print()
    print("将以下环境变量添加到 shell 配置中：")
    print(f'export REDDIT_CLIENT_ID="{client_id}"')
    print(f'export REDDIT_CLIENT_SECRET="{client_secret}"')
    print(f'export REDDIT_REFRESH_TOKEN="{tokens.get("refresh_token")}"')


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def cmd_search(args):
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    subreddits = (
        [s.strip() for s in args.subreddits.split(",") if s.strip()]
        if args.subreddits
        else None
    )

    print(f"[*] 搜索 {len(keywords)} 个品牌词 | 排序={args.sort} 时间={args.time}")

    client = RedditClient(request_delay=args.delay)
    state = _load_state()
    after_utc = 0.0

    if args.incremental:
        after_utc = max(
            state.get(_state_key(kw), {}).get("last_utc", 0) for kw in keywords
        ) if state else 0

    results = client.search_brands(
        keywords=keywords,
        subreddits=subreddits,
        sort=args.sort,
        time_filter=args.time,
        limit_per_keyword=args.limit,
        after_utc=after_utc,
    )

    print_summary(results)
    if args.output:
        save_results(results, Path(args.output))
    else:
        save_results(results)

    now_utc = time.time()
    for kw in keywords:
        state[_state_key(kw)] = {"last_utc": now_utc, "last_run": datetime.now(timezone.utc).isoformat()}
    _save_state(state)


def cmd_subreddit(args):
    subreddits = [s.strip() for s in args.name.split(",") if s.strip()]
    print(f"[*] 获取 {len(subreddits)} 个子版块帖子 | 排序={args.sort}")

    client = RedditClient(request_delay=args.delay)
    results: dict[str, list[dict]] = {}

    for sub in subreddits:
        print(f"  r/{sub} ...", flush=True)
        try:
            posts = client.subreddit_posts(
                subreddit=sub, sort=args.sort,
                time_filter=args.time, limit=args.limit,
            )
        except Exception as e:
            print(f"    [!] r/{sub} 请求失败: {e}", flush=True)
            posts = []
        results[f"r/{sub}"] = posts
        print(f"    → {len(posts)} 条帖子", flush=True)

    print_summary(results)
    save_results(results, tag="subreddit")


def cmd_monitor(args):
    keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
    subreddits = (
        [s.strip() for s in args.subreddits.split(",") if s.strip()]
        if args.subreddits
        else None
    )
    interval = args.interval

    print(f"[*] 持续监控 {len(keywords)} 个品牌词")
    print(f"    间隔: {interval}s  排序: {args.sort}")
    print(f"    Ctrl+C 退出")
    print()

    client = RedditClient(request_delay=args.delay)
    round_num = 0

    while True:
        round_num += 1
        state = _load_state()

        after_utc = 0.0
        if state:
            utcs = [
                state.get(_state_key(kw), {}).get("last_utc", 0) for kw in keywords
            ]
            after_utc = min(utcs) if utcs else 0

        print(f"\n{'─' * 60}")
        print(f"[轮次 {round_num}] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        if after_utc:
            dt = datetime.fromtimestamp(after_utc, tz=timezone.utc)
            print(f"  增量起点: {dt.strftime('%Y-%m-%d %H:%M:%S UTC')}")
        print(f"{'─' * 60}")

        try:
            results = client.search_brands(
                keywords=keywords,
                subreddits=subreddits,
                sort=args.sort,
                time_filter="day",
                limit_per_keyword=args.limit,
                after_utc=after_utc,
            )
        except Exception as e:
            print(f"  [!] 请求出错: {e}")
            print(f"  等待 {interval}s 后重试...")
            time.sleep(interval)
            continue

        total_new = sum(len(p) for p in results.values())
        if total_new > 0:
            print_summary(results)
            save_results(results, tag="monitor")
        else:
            print("  无新帖子")

        now_utc = time.time()
        for kw in keywords:
            state[_state_key(kw)] = {
                "last_utc": now_utc,
                "last_run": datetime.now(timezone.utc).isoformat(),
            }
        _save_state(state)

        print(f"\n  下次检查: {interval}s 后")
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            print("\n监控已停止。")
            break


def cmd_auth(args):
    cid = args.client_id or os.environ.get("REDDIT_CLIENT_ID", "")
    secret = args.client_secret or os.environ.get("REDDIT_CLIENT_SECRET", "")
    if not cid or not secret:
        print("需要提供 --client-id 和 --client-secret")
        print("或设置 REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET 环境变量")
        print()
        print("创建 Reddit App: https://www.reddit.com/prefs/apps")
        sys.exit(1)
    run_oauth_flow(cid, secret)


def main():
    parser = argparse.ArgumentParser(
        description="Reddit 竞品舆情监控",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", help="子命令")

    # -- search --
    p_search = sub.add_parser("search", help="搜索品牌词")
    p_search.add_argument(
        "--keywords", "-k", required=True,
        help="品牌词，逗号分隔 (如 'character.ai,talkie,janitor ai')",
    )
    p_search.add_argument(
        "--subreddits", "-s", default="",
        help="限制在这些子版块搜索，逗号分隔 (如 'CharacterAI,JanitorAI')",
    )
    p_search.add_argument("--sort", default="new", choices=["new", "relevance", "hot", "top", "comments"])
    p_search.add_argument("--time", default="week", choices=["hour", "day", "week", "month", "year", "all"])
    p_search.add_argument("--limit", type=int, default=50, help="每个关键词最多返回条数")
    p_search.add_argument("--delay", type=float, default=1.5, help="请求间隔秒数")
    p_search.add_argument("--incremental", "-i", action="store_true", help="增量拉取（只获取上次之后的帖子）")
    p_search.add_argument("--output", "-o", default="", help="输出目录")
    p_search.set_defaults(func=cmd_search)

    # -- subreddit --
    p_sub = sub.add_parser("subreddit", help="获取子版块帖子")
    p_sub.add_argument("--name", "-n", required=True, help="子版块名，逗号分隔")
    p_sub.add_argument("--sort", default="new", choices=["new", "hot", "top", "rising"])
    p_sub.add_argument("--time", default="week", choices=["hour", "day", "week", "month", "year", "all"])
    p_sub.add_argument("--limit", type=int, default=50)
    p_sub.add_argument("--delay", type=float, default=1.5)
    p_sub.set_defaults(func=cmd_subreddit)

    # -- monitor --
    p_mon = sub.add_parser("monitor", help="定期监控品牌词")
    p_mon.add_argument("--keywords", "-k", required=True, help="品牌词，逗号分隔")
    p_mon.add_argument("--subreddits", "-s", default="", help="限制子版块，逗号分隔")
    p_mon.add_argument("--interval", type=int, default=3600, help="检查间隔秒数 (默认 3600)")
    p_mon.add_argument("--sort", default="new")
    p_mon.add_argument("--limit", type=int, default=50)
    p_mon.add_argument("--delay", type=float, default=1.5)
    p_mon.set_defaults(func=cmd_monitor)

    # -- auth --
    p_auth = sub.add_parser("auth", help="OAuth 获取 refresh_token")
    p_auth.add_argument("--client-id", default="")
    p_auth.add_argument("--client-secret", default="")
    p_auth.set_defaults(func=cmd_auth)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)

    args.func(args)


if __name__ == "__main__":
    main()
