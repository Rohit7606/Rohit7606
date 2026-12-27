"""Refresh public activity and PRs together through the last completed UTC day."""

import json
import re
import subprocess
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape

from activity import calendar
from clock import root, sha256, templates, validated
from console_style import console
from github_api import Client, Failure, ensure
from signal_rack import description, render, summarize
from spectrum import letters

ACCOUNT = "Rohit7606"
CONFIG = json.loads((templates / "console.json").read_bytes())
CACHE = templates / "github.json"
ASSET = re.compile(r"assets/((?:compact|hero|console)-[a-z-]+)-[a-f0-9]{16}\.svg")
BOUNDS = {
    "morning": [885, 323, 166, 125],
    "day": [835, 302, 157, 117],
    "sunset": [885, 323, 166, 125],
    "night": [862, 310, 162, 121],
}


def collect():
    api = Client(48)
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=364)
    history = calendar(api, ACCOUNT, start, end)
    daily = history["daily"]
    ensure(len(daily) == 365 and sum(daily) == sum(history["categories"].values()))
    pulls = api.search(ACCOUNT, start, end)
    counts = Counter()
    merged = closed = 0
    seen = set()
    for row in pulls:
        ensure(row["user"]["login"] == ACCOUNT and row["id"] not in seen)
        seen.add(row["id"])
        ensure(start <= date.fromisoformat(row["created_at"][:10]) <= end)
        repo = row["repository_url"].removeprefix("https://api.github.com/repos/")
        ensure(re.fullmatch(r"[\w.-]+/[\w.-]+", repo))
        if repo not in counts:
            info = api.get("/repos/" + repo)
            ensure(info["visibility"] == "public" and info["full_name"] == repo)
        counts[repo] += 1
        if row["pull_request"]["merged_at"] and row["pull_request"]["merged_at"][
            :10
        ] <= str(end):
            merged += 1
        elif row["closed_at"] and row["closed_at"][:10] <= str(end):
            closed += 1
    prs = {
        "opened": len(pulls),
        "mergedSubset": merged,
        "closedUnmerged": closed,
        "repositories": len(counts),
        "byRepo": [
            list(item)
            for item in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        ],
    }
    return {
        "end": str(end),
        "collected": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "daily": daily,
        "prs": prs,
    }


def reading(data):
    start = date.fromisoformat(data["end"]) - timedelta(days=364)
    values = data["daily"]
    ensure(len(values) == 365 and all(type(v) is int and v >= 0 for v in values))
    desc = (
        f"{sum(values)} public contribution units from {start} through {data['end']} UTC (365 days). "
        "Cumulative public units over the full year. Each column ends at the latest included day. "
        "Linear scale from zero to the annual total."
    )
    return {
        "start": str(start),
        "end": data["end"],
        "total": sum(values),
        "collected": data["collected"],
        "description": desc,
        "concept": "C",
        "values": values,
        "active": sum(v > 0 for v in values),
    }


def workspace(svg, stats, panel):
    metadata = json.dumps(stats, separators=(",", ":")).replace('"', "&#34;")
    begin = svg.index("<desc>")
    end = svg.index("</metadata>") + len("</metadata>")
    svg = (
        svg[:begin]
        + f"<desc>{stats['description']}</desc><metadata>{metadata}</metadata>"
        + svg[end:]
    )
    marker = '<g clip-path="url(#display)">'
    start = svg.index(marker) + len(marker)
    stop = svg.index("</g></g></g>", start) + len("</g></g>")
    return svg[:start] + panel + svg[stop:]


def rack(data, period, name):
    p = CONFIG["periods"][period]
    dark = "-dark" in name
    theme = "dark" if dark else "light"
    lock = p.get("darkLock") if dark else None
    bg, ink = (p["dusk"], p["moon"]) if dark else (p["paper"], p["ink"])
    if lock:
        bg, ink = lock["nameplate"], lock["ink"]
    options = CONFIG if name.endswith("-motion") else {**CONFIG, "motion": "static"}
    small = "compact" in name
    svg = render(data, options, theme, small)
    svg = console(svg, CONFIG, p, theme, lock, bg, ink)
    heading = letters(
        CONFIG["font"],
        "Engineering console",
        0,
        23,
        14 if small else 16,
        lock["consoleHeading"] if lock else ink,
    )
    return re.sub(r"<text [^>]+>Engineering console</text>", heading, svg)


def generate(data):
    stats = reading(data)
    prs = summarize(data["prs"], ACCOUNT, data["end"])
    panels = json.loads(
        subprocess.check_output(
            ["node", str(templates / "monitor.mjs")],
            input=json.dumps(
                {"reading": stats, "panels": list(BOUNDS.values())}
            ).encode(),
            timeout=20,
        )
    )
    updates = {}
    previous = set()
    for period, panel in zip(BOUNDS, panels, strict=True):
        validated(period)
        template = templates / f"{period}.txt"
        md = template.read_text(encoding="utf-8")
        paths = {m[0]: m[1] for m in ASSET.finditer(md)}
        ensure(len(paths) == 16)
        for old, name in paths.items():
            previous.add(root / old)
            if name.startswith("console-"):
                svg = rack(prs, period, name)
            else:
                svg = workspace((root / old).read_text(encoding="utf-8"), stats, panel)
            payload = svg.encode("utf-8")
            new = f"assets/{name}-{sha256(payload).hexdigest()[:16]}.svg"
            updates[root / new] = payload
            md = md.replace(old, new)
        md, n = re.subn(r'(?<=GitHub display\. )[^"]+', stats["description"], md)
        ensure(n == 1)
        md, n = re.subn(
            r'(?<=alt=")Engineering console\. [^"]+',
            escape(description(prs, CONFIG["limit"])),
            md,
        )
        ensure(n == 1)
        updates[template] = md.encode("utf-8")
    return updates, previous


def refresh():
    old = json.loads(CACHE.read_bytes())
    try:
        data = collect()
        ensure(data["end"] >= old["end"])
    except (Failure, KeyError, ValueError, AttributeError, TypeError, OSError) as error:
        reason = str(error) if isinstance(error, Failure) else type(error).__name__
        print(
            f"::warning::GitHub refresh failed ({reason}). Keeping the last verified statistics."
        )
        return
    print(
        "GitHub through",
        data["end"],
        "UTC:",
        sum(data["daily"]),
        "public units,",
        data["prs"]["opened"],
        "PRs opened,",
        data["prs"]["mergedSubset"],
        "merged",
    )
    if {**data, "collected": old["collected"]} == old:
        return
    updates, previous = generate(data)
    for path, content in updates.items():
        path.write_bytes(content)
    for key in BOUNDS:
        validated(key)
    CACHE.write_bytes((json.dumps(data, indent=2) + "\n").encode())
    for path in (root / "assets").glob("*.svg"):
        if (
            ASSET.fullmatch("assets/" + path.name)
            and path not in previous
            and path not in updates
        ):
            path.unlink()


if __name__ == "__main__":
    refresh()
