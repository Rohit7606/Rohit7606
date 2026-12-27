"""Refresh the LeetCode snapshot and regenerate all period variants together."""
import json
import re
import subprocess
import time

from clock import root, templates, sha256, validated
from spectrum import apply_typography, component, snapshot, validate

periods = ("morning", "day", "sunset", "night")
picture = re.compile(rb"<picture>\n(?=  <source [^\n]+assets/spectrum-).*?</picture>", re.S)
asset_reference = re.compile(rb'assets/spectrum-[a-z-]+-[0-9a-f]{16}\.svg')
settings = json.loads((templates / "spectrum.json").read_bytes())
cache = templates / "leetcode.json"


def render_period(key, current, badge):
    cfg = {**settings, "surface": settings["palettes"][key]}
    files, markdown = component(cfg, badge, current, "verified")
    _, block = markdown.split("<picture>", 1)
    block = "<picture>" + block.rstrip("\n")
    assets = {}
    for name, svg in files.items():
        data = apply_typography(svg, cfg).encode("utf-8")
        path = f"assets/{name[:-4]}-{sha256(data).hexdigest()[:16]}.svg"
        assets[path] = data
        block = block.replace(f"assets/{name}", path)
    return block.encode("utf-8"), assets


def apply_snapshot(current):
    validate(current, settings["account"])
    previous = validate(json.loads(cache.read_bytes()), settings["account"])
    if current["counts"] == previous["counts"] and current["knight"] == previous["knight"]:
        return False

    badge = (templates / "knight.png").read_bytes()
    updates = {}
    aliases = set()
    for key in periods:
        validated(key)
        path = templates / f"{key}.txt"
        approved = path.read_bytes().replace(b"\r\n", b"\n")
        block, assets = render_period(key, current, badge)
        updated, count = picture.subn(lambda _: block, approved)
        if count != 1 or set(asset_reference.findall(block)) != {name.encode() for name in assets}:
            raise ValueError(f"Unexpected spectrum markup for {key}")
        aliases.update(ref.decode() for ref in asset_reference.findall(approved))
        updates.update({root / name: data for name, data in assets.items()})
        updates[path] = updated

    # Keep the previous generation available for cached copies of the README.
    active = {path for path in updates if path.parent == root / "assets"}
    keep = active | {root / name for name in aliases}
    for path, data in updates.items():
        path.write_bytes(data)
    for key in periods:
        validated(key)
    cache.write_bytes((json.dumps(current, indent=2) + "\n").encode("utf-8"))
    for path in (root / "assets").glob("spectrum-*.svg"):
        if path not in keep:
            path.unlink()
    return True


def refresh():
    for attempt in range(3):
        try:
            current = snapshot(settings["account"])
            break
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as error:
            if attempt == 2:
                print(f"::warning::LeetCode refresh failed ({type(error).__name__}). Retaining the last verified spectrum.")
                return
            time.sleep(2 ** attempt)

    updated = apply_snapshot(current)
    summary = ", ".join(f"{name} {count}" for name, count in current["counts"].items())
    print(f"{'Updated' if updated else 'Unchanged'} LeetCode counts: {summary}")


if __name__ == "__main__":
    refresh()
