"""
Snapshot the Apple Podcasts Turkey Top 100 chart and resolve each show's RSS feed.

Usage:  python fetch_chart.py            # writes data/chart/<YYYY>-W<ww>.csv (ISO week, Turkey time)
Source: Apple's official chart feed (the same data Podchaser shows; Podchaser itself returns 403 to scripts)
        + iTunes lookup API for feedUrl.
"""
import csv, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path
import requests

CHART_URL = "https://rss.marketingtools.apple.com/api/v2/tr/podcasts/top/100/podcasts.json"
LOOKUP_URL = "https://itunes.apple.com/lookup"
TR = timezone(timedelta(hours=3))
HERE = Path(__file__).parent
OUT_DIR = HERE / "data" / "chart"
UA = {"User-Agent": "Mozilla/5.0 (podcast-chart-tracker)"}


def iso_week_label(dt):
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def get_json(url, params=None, tries=5):
    """Apple's chart endpoint intermittently returns 504 / times out; retry with backoff."""
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, timeout=45, headers=UA)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith(("application/json", "text/javascript")):
                return r.json()
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
        print(f"  retry {i + 1}/{tries} for {url.split('?')[0]} ({last})", file=sys.stderr)
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"giving up on {url}: {last}")


def main():
    now = datetime.now(TR)
    chart = get_json(CHART_URL)["feed"]
    results = chart["results"]
    ids = [r["id"] for r in results]
    lk = get_json(LOOKUP_URL, params={"id": ",".join(ids), "country": "tr", "entity": "podcast"})["results"]
    by_id = {str(r.get("collectionId")): r for r in lk}
    overrides = {}
    ov_path = HERE / "feed_overrides.csv"
    if ov_path.exists():
        overrides = {o["apple_id"]: o["feed_url"] for o in csv.DictReader(open(ov_path, encoding="utf-8-sig"))}

    rows = []
    for rank, r in enumerate(results, 1):
        L = by_id.get(r["id"], {})
        if not L.get("feedUrl") and r["id"] in overrides:
            L = {**L, "feedUrl": overrides[r["id"]]}
        rows.append({
            "snapshot_at": now.strftime("%Y-%m-%dT%H:%M"),
            "chart_updated": chart.get("updated", ""),
            "rank": rank,
            "apple_id": r["id"],
            "name": r["name"],
            "publisher": r.get("artistName", ""),
            "genre": ", ".join(g["name"] for g in r.get("genres", [])),
            "feed_url": L.get("feedUrl", ""),
            "apple_url": r.get("url", ""),
            "is_karnaval": "karnaval" in r.get("artistName", "").lower(),
        })

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"{iso_week_label(now)}.csv"
    with open(out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    missing = [x["name"] for x in rows if not x["feed_url"]]
    print(f"{out}: {len(rows)} shows, {len(rows) - len(missing)} with feed URL")
    if missing:
        print("no feedUrl:", "; ".join(missing))


if __name__ == "__main__":
    main()
