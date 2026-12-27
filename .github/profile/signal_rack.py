"""Static H-C. Input is the verified annual rollup, never a second API call."""

import re
from datetime import date, timedelta
from html import escape
from math import ceil

DIGITS = [
    (31, 17, 17, 17, 17, 17, 31),
    (4, 12, 4, 4, 4, 4, 14),
    (31, 1, 1, 31, 16, 16, 31),
    (31, 1, 1, 31, 1, 1, 31),
    (17, 17, 17, 31, 1, 1, 1),
    (31, 16, 16, 31, 1, 1, 31),
    (31, 16, 16, 31, 17, 17, 31),
    (31, 1, 2, 4, 8, 8, 8),
    (31, 17, 17, 31, 17, 17, 31),
    (31, 17, 17, 31, 1, 1, 31),
]
MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def summarize(facts, account, end):
    cutoff = date.fromisoformat(end)
    start = cutoff - timedelta(days=364)
    n, m, c = (facts[k] for k in ("opened", "mergedSubset", "closedUnmerged"))
    items = sorted(facts["byRepo"], key=lambda a: (-a[1], a[0]))
    if (
        not account
        or not 0 <= m <= m + c <= n
        or len(items) != facts["repositories"]
        or len({r.casefold() for r, _ in items}) != len(items)
        or sum(v for _, v in items) != n
        or any(v <= 0 or not re.fullmatch(r"[\w.-]+/[\w.-]+", r) for r, v in items)
    ):
        raise ValueError("Invalid annual totals")
    return {
        "start": str(start),
        "end": end,
        "opened": n,
        "merged": m,
        "closed": c,
        "active": n - m - c,
        "repos": [
            (r, v, r.split("/")[0].casefold() != account.casefold()) for r, v in items
        ],
    }


def rows(data, limit):
    repos = data["repos"]
    if type(limit) is not int or not 2 <= limit <= 10:
        raise ValueError("Invalid display limit")
    if len(repos) <= limit:
        return repos
    rest = repos[limit - 1 :]
    return repos[: limit - 1] + [
        (f"{len(rest)} other repos", sum(v for _, v, _ in rest), None)
    ]


def description(data, limit):
    totals = (
        f"Engineering console. Public PRs authored from {data['start']} through {data['end']} UTC. "
        f"{data['opened']} opened, {data['merged']} merged, {data['active']} open, {data['closed']} closed without merge at cutoff. "
        f"{len(data['repos'])} repositories."
    )
    return totals + "".join(
        f" {r}{' (external)' if ext else ''} {v}." for r, v, ext in rows(data, limit)
    )


def stamp(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def render(data, opt, theme, small=False):
    colors = opt["tokens"] | opt[theme]
    if any(not re.fullmatch("#[0-9a-fA-F]{6}", v) for v in colors.values()):
        raise ValueError("Invalid color")
    items = rows(data, opt["limit"])
    n, m, c, o = (data[k] for k in ("opened", "merged", "closed", "active"))
    count = len(data["repos"])
    w = 336 if small else 852
    top = 58 if small else 44
    rack_h = 78 + 31 * max(1, len(items)) if small else 218
    h = top + 190 + rack_h + 24 if small else top + 244
    desc = escape(description(data, opt["limit"]))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img"><title>Engineering console</title><desc>{desc}</desc>'
    ]

    variant = opt.get("motion", "static")
    if variant not in ("static", "B", "H"):
        raise ValueError("Unknown console motion")
    rules = []

    def rect(x, y, width, height, key, r=0, border=None, delay=None):
        motion = ""
        if variant != "static" and delay is not None:
            # Only occupied cells and exact (including fractional) meter fills.
            ident = f"p{len(rules)}"
            motion = f' class="{ident}"'
            effect = f"ignite 290ms cubic-bezier(.22,.61,.36,1) {delay}ms backwards"
            if variant == "H":
                # One coherent wave in reading direction, down the stacked rack.
                position = (
                    (y + 0.25 * x) / (h + 84)
                    if small
                    else (x + 0.14 * y) / (w + 0.14 * h)
                )
                sweep = round(950 + 710 * position)
                effect += f",shine-{key} 260ms ease-in-out {sweep}ms"
            rules.append(f".{ident}{{animation:{effect}}}")
        edge = (
            f' stroke="{colors[border]}" stroke-width="{2 if border == "edge" else 1}"'
            if border
            else ""
        )
        parts.append(
            f'<rect x="{x:g}" y="{y:g}" width="{width:g}" height="{height:g}" rx="{r}" fill="{colors[key]}"{edge}{motion}/>'
        )

    def text(x, y, s, size=13, key="text", bold=600, right=False, mono=False, fit=0):
        family = "Consolas,monospace" if mono else "Arial,sans-serif"
        anchor = "end" if right else "start"
        attr = f' textLength="{fit}" lengthAdjust="spacingAndGlyphs"' if fit else ""
        parts.append(
            f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{bold}" text-anchor="{anchor}" fill="{colors[key]}"{attr}>{escape(str(s))}</text>'
        )

    def panel(x, y, width, height):
        rect(x - 3, y - 3, width + 6, height + 6, "rim", 6)
        rect(x, y, width, height, "bezel", 5)
        rect(x + 4, y + 4, width - 8, height - 8, "screen", 3)

    text(0, 23, "Engineering console", 21 if small else 22, "pageText", 700)
    dates = (
        " – ".join(stamp(date.fromisoformat(data[k])) for k in ["start", "end"])
        + " · UTC"
    )
    text(0 if small else w - 1, 43 if small else 22, dates, 12, "date", 400, not small)
    rect(1, top + 1, w - 2, h - top - 2, "shell", 11, "edge")
    for y in (top + 5, h - 6):
        rect(12, y, w - 24, 1, "rim")
    x = 14
    y = top + 13
    panel(x, y, 308 if small else 218, 169 if small else 218)
    text(30, y + 24, "PUBLIC PULL REQUESTS", 12, "muted", 700, mono=True)
    step = min(8, (126 if small else 170) / (6 * len(str(n)) - 1))
    if not small and len(str(n)) >= 3:
        step = min(step, 43 / 7)
    for i, digit in enumerate(str(n)):
        for j, code in enumerate(DIGITS[int(digit)]):
            for k, bit in enumerate((16, 8, 4, 2, 1)):
                if code & bit:
                    rect(
                        30 + (i * 6 + k) * step,
                        y + 39 + j * step,
                        step + 0.05,
                        step + 0.05,
                        "text",
                    )
    end = 30 + (len(str(n)) * 6 - 1) * step
    if small or len(str(n)) >= 3:
        text(30, y + 112 if small else y + 102, "opened", 14)
    else:
        text(end + 13, y + 65, "opened", 15)
    gx, gy = (177, y + 46) if small else (30, y + 109)
    span = 128 if small else 176
    if n == 0:
        text(gx, gy + 28, "No activity", 14, "muted")
    elif n <= 112:
        cols = 14 if n <= 56 else 19
        pitch = min(span / cols, (62 if small else 51) / ceil(n / cols))
        for i in range(n):
            a, b = gx + i % cols * pitch, gy + i // cols * pitch
            length = pitch - 1.6
            if i < m:
                rect(
                    a,
                    b,
                    length,
                    length,
                    "signal",
                    1,
                    delay=round(65 + 650 * i / max(1, n - 1)),
                )
            else:
                rect(a, b, length, length, "screen", 1, "external")
                if i >= m + o:
                    parts.append(
                        f'<path d="M{a + 1:g} {b + 1:g}l{length - 2:g} {length - 2:g}" stroke="{colors["external"]}"/>'
                    )
    else:
        for i, (label, v) in enumerate([("Open", o), ("Closed", c)]):
            text(gx, gy + 16 + i * 21, label, 13, "muted")
            text(gx + span, gy + 16 + i * 21, v, 13, right=True, mono=True)
    text(30, y + (137 if small else 177), f"{m} merged", 15)
    key = (
        "1 cell per PR · filled = merged"
        if not o and not c
        else "Filled merged · outline open"
    )
    if c:
        key = (
            "Filled merged · outline open · slash closed"
            if o
            else "Filled merged · slash closed"
        )
    if n > 112:
        key = "Closed excludes merges"
    if n:
        text(
            30,
            y + (156 if small else 199),
            key,
            11,
            "muted",
            400,
            fit=183 if len(key) > 33 and not small else 0,
        )
    x, y = (14, top + 193) if small else (248, top + 13)
    panel(x, y, 308 if small else 590, rack_h)
    text(
        x + 14,
        y + 24,
        f"{count} REPOSITORY" if count == 1 else f"{count} REPOSITORIES",
        12,
        "muted",
        700,
        mono=True,
    )
    text(x + (294 if small else 575), y + 24, "PRs opened", 12, "muted", 400, True)
    half = ceil(len(items) / 2)
    if not small:
        rect(x + 294, y + 38, 1, 151, "stroke")
    if not items:
        text(x + 14, y + 62, "No public PRs opened", 14, "muted")
    peak = max((v for _, v, _ in items), default=1)
    scale = max(1, ceil(peak / 11))
    slots = max(1, ceil(peak / scale))
    for i, (full, v, external) in enumerate(items):
        col, row = (0, i) if small else divmod(i, half)
        a = x + 14 + 288 * col
        b = y + 37 + row * 31
        width = 280 if small else 274
        rect(a, b, width, 27, "tile", 4, "stroke")
        ink = "external" if external else "text"
        label = full.split("/")[-1]
        if sum(r.split("/")[-1].lower() == label.lower() for r, _, _ in items) > 1:
            label = full
        if external:
            label = "* " + label
        digits = max(2, len(str(peak)))
        meter = a + width - 102 - digits * 8
        capacity = int((meter - a - 16) / 8.1)
        if len(label) > capacity:
            label = label[: capacity - 1] + "…"
        text(
            a + 10,
            b + 18,
            label,
            13,
            ink,
            fit=min(len(label) * 8, meter - a - 15)
            if len(label) * 13 > meter - a - 15
            else 0,
        )
        text(a + width - 10, b + 18, v, 13, ink, 700, True, True)
        for j in range(slots):
            left = meter + j * 7
            rect(left, b + 8, 6, 11, "inactive")
            amount = min(1, max(0, (v - j * scale) / scale))
            if amount:
                rect(
                    left,
                    b + 8,
                    6 * amount,
                    11,
                    "external" if external else "signal",
                    delay=round(
                        300
                        + 550 * i / max(1, len(items) - 1)
                        + 240 * j / max(1, slots - 1)
                    ),
                )
    if any(ex for _, _, ex in items):
        text(x + 14, y + rack_h - 12, "* External", 12, "external", 400)
    text(
        x + (294 if small else 575),
        y + rack_h - 12,
        f"{scale} PR{'s' if scale != 1 else ''} / segment",
        12,
        "muted",
        400,
        True,
    )
    if rules:
        frames = "@keyframes ignite{from{opacity:.28}to{opacity:1}}"
        if variant == "H":
            for key in ("signal", "external"):
                rgb = bytes.fromhex(colors[key][1:])
                peak = "#" + bytes(round(c + (255 - c) * 0.54) for c in rgb).hex()
                frames += f"@keyframes shine-{key}{{50%{{fill:{peak}}}}}"
        parts.insert(
            1,
            "<style>@media (prefers-reduced-motion:no-preference){"
            + frames
            + "".join(rules)
            + "}</style>",
        )
    return "".join(parts) + "</svg>"
