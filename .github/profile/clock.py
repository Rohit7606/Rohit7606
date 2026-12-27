"""Select the approved profile at execution time, leaving the last good README on failure."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from html import escape
from pathlib import Path
import re
from urllib.parse import urlsplit

root = Path(__file__).resolve().parents[2]
templates = Path(__file__).parent
resume_placeholder = b'href="{{RESUME_URL}}"'


def period(hour):
    if 6 <= hour < 11:
        return "morning"
    if 11 <= hour < 17:
        return "day"
    if 17 <= hour < 20:
        return "sunset"
    return "night"


def resume_href():
    url = (templates / "resume-url.txt").read_text(encoding="utf-8").strip()
    if not url or any(
        char.isspace() or ord(char) < 32 or ord(char) == 127 or char in '\\<>"'
        for char in url
    ):
        raise ValueError("resume-url.txt must contain one HTTPS URL")
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username is not None:
        raise ValueError("resume-url.txt must contain one HTTPS URL")
    return f'href="{escape(url, quote=True)}"'.encode("utf-8")


def validated(key):
    data = (templates / (key + ".txt")).read_bytes()
    if data.count(resume_placeholder) != 1 or data.count(b"{{RESUME_URL}}") != 1:
        raise ValueError("Expected one résumé link in the profile template")
    data = data.replace(resume_placeholder, resume_href())
    paths = set(re.findall(r'(?:src|srcset)="(assets/[^"]+)"', data.decode()))
    if len(paths) != 148 or b'CREDITS.md' in data or b'Android is a trademark' in data:
        raise ValueError("Unexpected profile template")
    if b'Android is a trademark' not in (root / "CREDITS.md").read_bytes():
        raise ValueError("Missing credits")
    for path in paths:
        if not re.fullmatch(r'assets/[\w-]+-[0-9a-f]{16}\.svg', path):
            raise ValueError(path)
        if not path.endswith("-" + sha256((root / path).read_bytes()).hexdigest()[:16] + ".svg"):
            raise ValueError(path)
    return data


if __name__ == "__main__":
    key = period(datetime.now(timezone(timedelta(hours=5, minutes=30))).hour)
    data = validated(key)
    target = root / "README.md"
    if target.read_bytes() != data:
        pending = root / ".README.tmp"
        pending.write_bytes(data)
        pending.replace(target)
    print("Verified", key, "profile")
