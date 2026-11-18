"""Shared helpers for the weekly sponsorship tracker.

HOSTS / TRACKERS / dur_to_min / detect are copied from the per-show feed_teardown.py
so the tracker labels hosting platforms the same way the manual teardowns did.
"""
import csv, html, re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).parent
DATA = HERE / "data"
TR = timezone(timedelta(hours=3))

TRACKERS = {
    "podtrac": "Podtrac", "chtbl": "Chartable", "op3.dev": "OP3",
    "pdst.fm": "Podsights/Spotify", "podscribe": "Podscribe", "mgln.ai": "Magellan",
    "claritaspod": "Claritas", "arttrk": "Artsai", "pfx.vpixl": "Veritone",
    "dts.podtrac": "Podtrac", "verifi.podscribe": "Podscribe",
}
HOSTS = {
    "omny": "Omny Studio", "megaphone": "Megaphone", "acast": "Acast", "libsyn": "Libsyn",
    "anchor": "Spotify for Creators", "spotify": "Spotify for Creators", "buzzsprout": "Buzzsprout",
    "simplecast": "Simplecast", "art19": "ART19", "transistor": "Transistor",
    "captivate": "Captivate", "podbean": "Podbean", "soundcloud": "SoundCloud",
    "spreaker": "Spreaker", "rss.com": "RSS.com", "podcastics": "Podcastics",
}


def dur_to_min(d):
    if not d:
        return None
    d = str(d).strip()
    if d.isdigit():
        return int(d) / 60
    parts = [int(p) for p in d.split(":") if p.isdigit()]
    secs = 0
    for p in parts:
        secs = secs * 60 + p
    return secs / 60 if parts else None


def detect(url, table):
    u = (url or "").lower()
    return sorted({v for k, v in table.items() if k in u})


# ---- weeks & months -------------------------------------------------------
# ISO week (Mon-Sun) in Turkey time. A week belongs to the month of its Thursday,
# so every week sits in exactly one month (same rule ISO uses for the year).

def week_label(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


def week_month(d: date) -> str:
    thu = week_start(d) + timedelta(days=3)
    return thu.strftime("%Y-%m")


def complete_weeks(n: int, today: date | None = None):
    """The last n complete ISO weeks before the current one, oldest first, as (monday, sunday)."""
    today = today or datetime.now(TR).date()
    this_mon = week_start(today)
    return [(this_mon - timedelta(weeks=k), this_mon - timedelta(weeks=k) + timedelta(days=6))
            for k in range(n, 0, -1)]


# ---- text -----------------------------------------------------------------
HREF = re.compile(r'href\s*=\s*["\']([^"\']+)["\']', re.I)
BARE_URL = re.compile(r'https?://[^\s<>"\')\]]+', re.I)
TAG = re.compile(r"<[^>]+>")


def html_to_text(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>", "\n", s or "")
    s = html.unescape(TAG.sub("", s))
    s = re.sub(r"[ \t\xa0]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s).strip()


def extract_links(s: str):
    seen, out = set(), []
    for u in HREF.findall(s or "") + BARE_URL.findall(html.unescape(s or "")):
        u = u.rstrip(".,;:")
        if u not in seen:
            seen.add(u)
            out.append(u)
    return out


def latest_chart():
    files = sorted((DATA / "chart").glob("*.csv"))
    if not files:
        raise SystemExit("no chart snapshot; run fetch_chart.py first")
    return files[-1], list(csv.DictReader(open(files[-1], encoding="utf-8-sig")))


def write_csv(path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or (list(rows[0]) if rows else ["empty"])
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
