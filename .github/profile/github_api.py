"""Read-only GitHub transport. Never print response bodies or forward a redirect."""

import http.client
import json
import os
import re
import subprocess
import time
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


class Failure(Exception):
    """Only constant, log-safe failure codes cross the transport boundary."""


def ensure(condition, code="schema"):
    if not condition:
        raise Failure(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, headers, body):
    req = Request("https://api.github.com" + path, data=body, headers=headers)
    try:
        result = build_opener(NoRedirect).open(req, timeout=20)
    except HTTPError as exc:
        result = exc
    with result:
        raw = result.read(12_000_001)
        ensure(len(raw) <= 12_000_000, "response-size")
        return result.status, {k.lower(): v for k, v in result.headers.items()}, raw


class Client:
    def __init__(self, budget, transport=request, sleep=time.sleep):
        self.transport, self.sleep = transport, sleep
        self.budget = budget
        self.calls = {"rest": 0, "search": 0, "graphql": 0}
        self.points = 0
        self.cache = {}
        self.remaining = {}
        self.blocked = False

    def charge(self, kind):
        ensure(not self.blocked, "rate-limit")
        ensure(self.budget > 0, "budget")
        self.budget -= 1
        self.calls[kind] += 1

    def fetch(self, path, body=None, refresh=False):
        ensure(
            re.fullmatch(
                r"/(?:users|repos|search)/[a-zA-Z0-9._~/?%&=:+-]+|/graphql", path
            )
        )
        kind = (
            "graphql" if body else "search" if path.startswith("/search/") else "rest"
        )
        previous = self.cache.get(path) if not body else None
        if previous and not refresh:
            return previous[1:]
        headers = {
            "User-Agent": "profile-public-refresh",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2026-03-10",
        }
        if previous and previous[0]:
            headers["If-None-Match"] = previous[0]

        if body:
            headers["Content-Type"] = "application/json"
        if os.getenv("GH_TOKEN"):
            headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
        for attempt in range(3):
            ensure(self.remaining.get(kind, 1) > 0, "rate-limit")
            self.charge(kind)
            try:
                if body and "Authorization" not in headers:
                    # Only GraphQL queries, using an existing local gh login if available.
                    run = subprocess.run(
                        [
                            "gh",
                            "api",
                            "--hostname",
                            "github.com",
                            "graphql",
                            "--input",
                            "-",
                        ],
                        check=False,
                        input=body,
                        capture_output=True,
                        timeout=30,
                    )
                    ensure(run.returncode == 0, "graphql-cli")
                    status, h, raw = 200, {}, run.stdout
                else:
                    status, h, raw = self.transport(path, headers, body)
            except (
                OSError,
                URLError,
                http.client.HTTPException,
                subprocess.TimeoutExpired,
            ):
                status, h, raw = 503, {}, b""
            if "x-ratelimit-remaining" in h:
                self.remaining[kind] = int(h["x-ratelimit-remaining"])
            if status == 304 and previous:
                return previous[1:]
            if status == 200:
                try:
                    payload = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise Failure("invalid-json") from None
                links = h.get("link", "")
                if not body:
                    self.cache[path] = (h.get("etag"), payload, links)
                return payload, links
            limited = (
                status == 429
                or status == 403
                and (
                    "retry-after" in h
                    or h.get("x-ratelimit-remaining") == "0"
                    or b"rate limit" in raw.lower()
                )
            )
            if limited:
                wait = h.get("retry-after", "")
                if (
                    h.get("x-ratelimit-remaining") == "0"
                    or not wait.isdigit()
                    or int(wait) > 10
                    or attempt == 2
                ):
                    self.blocked = True
                    raise Failure("rate-limit")
                self.sleep(max(int(wait), 2**attempt))
                continue
            if status not in (408, 500, 502, 503, 504):
                raise Failure(
                    {401: "authentication", 403: "permission", 404: "unavailable"}.get(
                        status, "http"
                    )
                )
            if attempt < 2:
                self.sleep(2**attempt)
        raise Failure("temporary")

    def get(self, path):
        return self.fetch(path)[0]

    def query(self, query, variables):
        ensure(query.startswith("query") and "mutation" not in query)
        result, _ = self.fetch(
            "/graphql", json.dumps({"query": query, "variables": variables}).encode()
        )
        ensure(not result.get("errors") and result.get("data"), "graphql-partial")
        data = result["data"]
        rate = data.get("rateLimit", {})
        self.points += rate.get("cost", 0)
        if "remaining" in rate:
            self.remaining["graphql"] = rate["remaining"]
        return data

    def pages(self, path, **params):
        for page in range(1, 101):
            rows, links = self.fetch(
                path + "?" + urlencode(dict(params, per_page=100, page=page))
            )
            ensure(isinstance(rows, list))
            yield from rows
            if 'rel="next"' not in links:
                return
            ensure(len(rows) > 0, "pagination")
        raise Failure("page-limit")

    def search(self, account, start, end, field="created", kind="pr", before=None):
        """Inclusive dates. Compare unique IDs with each page's advertised total."""

        def collect(a, b):
            q = f"author:{account} is:public is:{kind} {field}:{a}..{b}"
            if before:
                q += f" created:<{before}"
            found = {}
            total = None
            for page in range(1, 11):
                path = "/search/issues?" + urlencode(
                    {
                        "q": q,
                        "sort": "created",
                        "order": "asc",
                        "per_page": 100,
                        "page": page,
                    }
                )
                data, links = self.fetch(path)
                n = data["total_count"]
                ensure(
                    type(n) is int and n >= 0 and data["incomplete_results"] is False,
                    "partial",
                )
                if n >= 1000:
                    ensure(a < b, "search-cap")
                    mid = a + timedelta(days=(b - a).days // 2)
                    return collect(a, mid) + collect(mid + timedelta(days=1), b)
                ensure(
                    total in (None, n) and isinstance(data["items"], list), "unstable"
                )
                total = n
                for item in data["items"]:
                    key = item["id"]
                    ensure(key not in found or item == found[key], "changed-page")
                    found[key] = item
                if 'rel="next"' not in links:
                    ensure(len(found) == n, "incomplete-pages")
                    return list(found.values())
            raise Failure("search-cap")

        return collect(start, end)
