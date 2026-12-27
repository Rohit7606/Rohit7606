import re


def tint(a, b, f):
    return (
        "#"
        + bytes(
            round(x + (y - x) * f)
            for x, y in zip(bytes.fromhex(a[1:]), bytes.fromhex(b[1:]), strict=True)
        ).hex()
    )


def recolor(svg, pairs):
    return re.sub(r"#[\da-fA-F]{6}\b", lambda m: pairs.get(m[0], m[0]), svg)


def console(svg, console, p, theme, lock, bg, ink):

    dark = theme == "dark"
    c = console["tokens"] | console[theme]
    new = {
        "screen": p["screen"],
        "tile": p["tile"],
        "signal": p["signal"],
        "text": "#f5fbff",
        "muted": p["label"],
        "external": "#ffd261",
        "inactive": tint(p["tile"], "#ffffff", 0.085),
        "stroke": tint(p["tile"], p["accent"], 0.35),
        "shell": tint(bg, p["accent"], 0.24 if dark else 0.12),
        "edge": tint(p["accent"], "#161927", 0.32),
        "rim": tint(bg, p["accent"], 0.49),
        "bezel": "#060913",
    }
    if lock:
        new.update(
            {
                key: lock[val]
                for key, val in {
                    "screen": "screen",
                    "tile": "tile",
                    "signal": "signal",
                    "muted": "label",
                    "inactive": "cell",
                    "stroke": "stroke",
                    "shell": "inner",
                    "edge": "outer",
                    "rim": "line",
                }.items()
            }
        )
    svg = recolor(svg, {c[k]: v for k, v in new.items()})
    for k in ["signal", "external"]:
        svg = svg.replace(tint(c[k], "#ffffff", 0.54), tint(new[k], "#ffffff", 0.54))
    svg = svg.replace('font-size="11"', 'font-size="12"')
    svg = re.sub(
        r' textLength="\d+" lengthAdjust="spacingAndGlyphs"(?=>[a-zA-Z0-9.-]{1,16}<)',
        "",
        svg,
    )
    return svg
