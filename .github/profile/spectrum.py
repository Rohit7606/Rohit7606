"""Render the approved LeetCode spectrum from a public snapshot."""

import base64
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from html import escape

URL = "https://leetcode.com/graphql/"
QUERY = """query Spectrum($name:String!){matchedUser(username:$name){username submitStatsGlobal{acSubmissionNum{difficulty count}} badges{displayName}}}"""
KEYS = ["All", "Easy", "Medium", "Hard"]


def validate(s, user):
    counts = s["counts"]
    if (
        s["user"] != user
        or s["source"] != URL
        or set(counts) != set(KEYS)
        or any(type(v) != int or not 0 <= v <= 999999999 for v in counts.values())
        or counts["All"] != sum(counts[k] for k in KEYS[1:])
        or type(s["knight"]) != bool
        or not s["utc"].endswith("Z")
        or datetime.fromisoformat(s["utc"][:-1] + "+00:00") > datetime.now(timezone.utc)
    ):
        raise ValueError("Invalid LeetCode snapshot")
    return s


def fetch(user):
    body = json.dumps({"query": QUERY, "variables": {"name": user}}).encode()
    command = (
        "$ErrorActionPreference = 'Stop'; "
        "$body = [Console]::In.ReadToEnd(); "
        f"Invoke-RestMethod -Method Post -MaximumRedirection 0 -TimeoutSec 18 -Uri {URL} "
        "-ContentType application/json -Body $body | ConvertTo-Json -Depth 12 -Compress"
    )
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", command],
        input=body,
        capture_output=True,
        timeout=25,
    )
    if result.returncode:
        raise OSError("LeetCode HTTP request failed")
    return json.loads(result.stdout)


def snapshot(user):
    response = fetch(user)
    if response.get("errors"):
        raise ValueError("Incomplete LeetCode response")
    matched = response["data"]["matchedUser"]
    rows = matched["submitStatsGlobal"]["acSubmissionNum"]
    if len(rows) != 4 or not isinstance(matched["badges"], list):
        raise ValueError("Incomplete LeetCode response")
    return validate(
        {
            "user": matched["username"],
            "source": URL,
            "utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "knight": "Knight" in [badge["displayName"] for badge in matched["badges"]],
            "counts": {row["difficulty"]: row["count"] for row in rows},
        },
        user,
    )


def component(cfg, badge, s, state):
    if hashlib.sha256(badge).hexdigest() != cfg["hash"]:
        raise ValueError("Badge changed")
    if s:
        validate(s, cfg["account"])
    desc = (
        "LeetCode snapshot unavailable"
        if not s
        else ("Last verified" if state == "stale" else "Snapshot")
        + " "
        + s["utc"]
        + ": "
        + ", ".join(
            str(s["counts"][k]) + " " + ("solved" if k == "All" else k) for k in KEYS
        )
        + (". Knight badge" if s["knight"] else "")
    )
    lines = ["## Problem solving", "", "<picture>"]
    files = {}
    for small in (True, False):
        for theme in ["dark", "light"]:
            for still in (True, False):
                name = (
                    "spectrum-"
                    + ("compact-" if small else "")
                    + theme
                    + ("-still" if still else "")
                    + ".svg"
                )
                media = (
                    ([f"(max-width: {cfg['compactThrough']}px)"] if small else [])
                    + [f"(prefers-color-scheme: {theme})"]
                    + ([] if still else ["(prefers-reduced-motion: no-preference)"])
                )
                lines.append((name, media))
                files[name] = render(cfg, badge, s, state, desc, theme, small, still)
    sources = lines[3:]
    lines = lines[:3]
    for i in range(0, len(sources), 2):
        for name, media in sources[i : i + 2][::-1]:
            lines.append(
                f'  <source media="{" and ".join(media)}" srcset="assets/{name}">'
            )
    lines.extend(
        [
            f'  <img width="100%" src="assets/spectrum-light-still.svg" alt="{escape(desc)}">',
            "</picture>",
        ]
    )
    return files, "\n".join(lines)


def render(cfg, badge, s, state, desc, theme, small, still):
    ink, muted, edge, green = cfg["surface"][theme]
    colors = cfg["difficulty"][theme]
    w, h = (360, 163) if small else (840, 112)
    if state == "stale":
        h += 24
    a = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img"><title>{escape(desc)}</title>'
    ]

    def text(x, y, v, size, color, mono=False, weight=700):
        family = "Consolas,monospace" if mono else "Arial,sans-serif"
        a.append(
            f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" font-family="{family}" fill="{color}">{v}</text>'
        )

    def box(x, y, width, height, c):
        a.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="1" fill="{c}"/>'
        )

    if not s:
        text(0, 36, "LeetCode snapshot unavailable", 16, muted)
        return (
            a[0].replace(f'height="{h}"', 'height="54"').replace(f"{w} {h}", f"{w} 54")
            + a[1]
            + "</svg>"
        )
    n = s["counts"]["All"]
    knight = s["knight"]
    x, y, span = (0, 82, 360) if small else (182, 17, 460 if knight else 658)
    if not small:
        box(156, 6, 1, 96, edge)
        if knight:
            box(666, 6, 1, 96, edge)
    text(0, 18 if small else 40, "Problems solved", 15, muted)
    text(
        0,
        62 if small else 91,
        n,
        min(44 if small else 52, 230 // len(str(n))),
        ink,
        True,
    )
    if not n:
        box(x, y, span, 16, edge)
    left = x
    for i, k in enumerate(KEYS[1:]):
        v = s["counts"][k]
        col = x + i * (span // 3)
        if v:
            width = span * v / n
            box(left, y, width, 16, colors[i])
            left += width
        box(col, y + 35, 8, 8, colors[i])
        text(col + 14, y + 43, k, 14, muted)
        text(
            col,
            154 if small else 91,
            v,
            min(29 if small else 32, 170 // len(str(v))),
            ink,
            True,
        )
    if knight:
        bx, by = (208, 6) if small else (681, 27)
        data = base64.b64encode(badge).decode()
        a.append(
            f'<g transform="translate({bx} {by})"><image id="badge" width="56" height="56" href="data:image/png;base64,{data}"/>'
        )
        if not still and cfg["shine"]:
            a.append(
                '<defs><mask id="cut" mask-type="alpha"><use href="#badge"/></mask><linearGradient id="gleam"><stop stop-color="white" stop-opacity="0"/><stop offset=".5" stop-color="white" stop-opacity=".43"/><stop offset="1" stop-color="white" stop-opacity="0"/></linearGradient></defs><style>@media(prefers-reduced-motion:no-preference){#pass{animation:shine 1150ms cubic-bezier(.3,.1,.25,1) 180ms}}@keyframes shine{from{transform:translateX(-38px) skewX(-19deg);opacity:0}25%,65%{opacity:1}to{transform:translateX(83px) skewX(-19deg);opacity:0}}</style><g mask="url(#cut)"><rect id="pass" width="25" height="56" fill="url(#gleam)" opacity="0"/></g>'
            )
        text(63, 25, "Knight", 20, green)
        text(63, 44, "Contest badge", 13, muted, False, 400)
        a.append("</g>")
    if state == "stale":
        text(
            0,
            h - 5,
            "Last verified " + s["utc"][:10] + " UTC · refresh failed",
            13,
            muted,
        )
    return "".join(a) + "</svg>"



def letters(font, text, x, y, height, ink, limit=500):
    path = []
    advance = 0
    for c in text:
        rows = font[c].split("/")
        for j, row in enumerate(rows):
            for run in re.finditer("1+", row):
                path.append(
                    f"M{advance + run.start()} {j}h{len(run[0])}v1H{advance + run.start()}Z"
                )
        advance += len(rows[0]) + 1
    width = advance - 1
    unit = min(height / 7, limit / width)
    return f'<path aria-label="{escape(text)}" transform="translate({x:g} {y - unit * 7:g}) scale({unit:g})" fill="{ink}" stroke="{ink}" stroke-width=".04" d="{"".join(path)}"/>'


def apply_typography(svg, cfg):
    def change(match):
        attrs = dict(re.findall(r'([\w-]+)="([^"]+)"', match[1]))
        label = match[2]
        x, y = float(attrs["x"]), float(attrs["y"])
        if label == "Contest badge":
            return ""
        if label == "Knight":
            return letters(cfg["glyphs"], label, x, 34, 14, attrs["fill"])
        if label.isdigit():
            total = x == 0 and y in (62, 91)
            return letters(
                cfg["glyphs"], label, x, y, 30 if total else 21,
                attrs["fill"], 140 if total else 103,
            )
        return match[0]

    return re.sub(r"<text ([^>]+)>([^<]+)</text>", change, svg)
