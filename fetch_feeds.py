"""
Fetch every feed in the latest chart snapshot, keep Turkish-language shows, and extract the
episodes published in the reporting window.

Usage:  python fetch_feeds.py [--weeks 8]
Writes: data/raw/<apple_id>/<YYYY-MM-DD>.xml.gz   raw feed, for audits and re-runs
        data/shows.csv                            one row per chart show: language, included?, fetch status
        data/episodes_raw.csv                     episodes in the window (TR shows only), one row per episode
"""
import argparse, csv, gzip, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import feedparser, requests
from common import (DATA, HERE, TR, HOSTS, TRACKERS, complete_weeks, detect, dur_to_min,
                    extract_links, html_to_text, latest_chart, week_label, week_month, write_csv)

UA = {"User-Agent": "Mozilla/5.0 (podcast-chart-tracker)"}
TR_CHARS = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
TR_WORDS = re.compile(r"\b(ve|bir|bu|ile|için|da|de|ne|mi|çok)\b", re.I)


def fetch(url, tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, timeout=60, headers=UA)
            if r.status_code == 200 and r.content:
                return r.content, None
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:
            last = type(e).__name__
        time.sleep(3 * (i + 1))
    return None, last


def looks_turkish(text):
    """Tiny heuristic for feeds whose <language> tag is missing or wrong."""
    return len(TR_CHARS.findall(text)) >= 3 or len(TR_WORDS.findall(text)) >= 5


def load_overrides():
    p = HERE / "language_overrides.csv"
    if not p.exists():
        return {}
    return {r["apple_id"]: r["include"].strip().lower() in ("yes", "true", "1")
            for r in csv.DictReader(open(p, encoding="utf-8-sig"))}


def best_description(e):
    """content:encoded is usually the full show notes; summary is often truncated."""
    cands = [c.get("value", "") for c in e.get("content", [])] + [e.get("summary", ""), e.get("subtitle", "")]
    return max(cands, key=len) if cands else ""


def process(show, start, end, today):
    out = {"apple_id": show["apple_id"], "rank": show["rank"], "name": show["name"],
           "publisher": show["publisher"], "is_karnaval": show["is_karnaval"],
           "feed_url": show["feed_url"], "language": "", "looks_turkish": "", "included": False,
           "status": "", "feed_title": "", "episodes_total": 0, "episodes_in_window": 0,
           "last_episode": "", "host_platform": ""}
    if not show["feed_url"]:
        out["status"] = "no feed url"
        return out, []
    raw, err = fetch(show["feed_url"])
    if raw is None:
        out["status"] = f"fetch failed: {err}"
        return out, []
    rawdir = DATA / "raw" / show["apple_id"]
    rawdir.mkdir(parents=True, exist_ok=True)
    with gzip.open(rawdir / f"{today}.xml.gz", "wb") as g:
        g.write(raw)

    f = feedparser.parse(raw)
    ch = f.feed
    out["feed_title"] = ch.get("title", "")
    out["language"] = (ch.get("language") or "").lower()
    sample = " ".join([ch.get("title", ""), ch.get("summary", "")] + [e.get("title", "") for e in f.entries[:10]])
    out["looks_turkish"] = looks_turkish(sample)
    out["episodes_total"] = len(f.entries)
    out["status"] = "ok" if f.entries else "ok (no episodes)"

    eps = []
    for e in f.entries:
        if not e.get("published_parsed"):
            continue
        pub_utc = datetime(*e.published_parsed[:6], tzinfo=timezone.utc)
        pub_tr = pub_utc.astimezone(TR)
        if not out["last_episode"] or pub_tr.isoformat() > out["last_episode"]:
            out["last_episode"] = pub_tr.strftime("%Y-%m-%dT%H:%M")
        d = pub_tr.date()
        if not (start <= d <= end):
            continue
        enc = e.enclosures[0] if e.get("enclosures") else {}
        enc_url = enc.get("href", "")
        desc_html = best_description(e)
        dm = dur_to_min(e.get("itunes_duration"))
        host = ",".join(detect(enc_url + " " + show["feed_url"], HOSTS))
        out["host_platform"] = out["host_platform"] or host
        eps.append({
            "week": week_label(d), "month": week_month(d),
            "apple_id": show["apple_id"], "show": show["name"], "chart_rank": show["rank"],
            "is_karnaval": show["is_karnaval"], "host_platform": host,
            "pub_date_tr": pub_tr.strftime("%Y-%m-%d %H:%M"),
            "ep_title": e.get("title", ""),
            "ep_type": e.get("itunes_episodetype", ""),
            "duration_min": round(dm, 1) if dm else "",
            "guid": e.get("id", "") or enc_url,
            "ep_url": e.get("link", ""),
            "enclosure": enc_url,
            "trackers": ",".join(detect(enc_url, TRACKERS)),
            "description": html_to_text(desc_html),
            "links": " ".join(extract_links(desc_html)),
        })
    out["episodes_in_window"] = len(eps)
    return out, eps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--weeks", type=int, default=8, help="number of complete ISO weeks to cover")
    a = ap.parse_args()
    weeks = complete_weeks(a.weeks)
    start, end = weeks[0][0], weeks[-1][1]
    today = datetime.now(TR).date().isoformat()
    chart_file, chart = latest_chart()
    print(f"chart {chart_file.name}: {len(chart)} shows · window {start} → {end} "
          f"({week_label(start)} … {week_label(end)})")

    overrides = load_overrides()
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda s: process(s, start, end, today), chart))

    shows, episodes = [], []
    for show, eps in results:
        lang_tr = show["language"].startswith("tr")
        inc = overrides.get(show["apple_id"], lang_tr)
        show["included"] = inc
        shows.append(show)
        if inc:
            episodes.extend(eps)
        if lang_tr != bool(show["looks_turkish"]) and show["apple_id"] not in overrides and show["status"].startswith("ok"):
            print(f"  check language: #{show['rank']} {show['name']} lang={show['language'] or '-'} "
                  f"looks_turkish={show['looks_turkish']}", file=sys.stderr)

    episodes.sort(key=lambda r: (r["pub_date_tr"], r["show"]), reverse=True)
    write_csv(DATA / "shows.csv", shows)
    write_csv(DATA / "episodes_raw.csv", episodes)

    ok = [s for s in shows if s["status"].startswith("ok")]
    inc = [s for s in shows if s["included"]]
    print(f"fetched {len(ok)}/{len(shows)} feeds in {time.time() - t0:.0f}s · "
          f"{len(inc)} Turkish shows included · {len(episodes)} episodes in window")
    for s in shows:
        if not s["status"].startswith("ok"):
            print(f"  FAILED #{s['rank']} {s['name']}: {s['status']}")


if __name__ == "__main__":
    main()
