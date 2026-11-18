"""
Build the dashboard tables from every labelled week in data/weeks/.

Usage:  python build_report.py
Writes: data/report/episodes.csv         one row per episode (all labels), no long descriptions
        data/report/episode_brands.csv   one row per sponsored episode x brand, with sector / parent
        data/report/shows.csv            one row per show on the latest chart snapshot
        data/report/run_log.csv          one row per build (appended)

Weeks already in data/weeks/ are kept as they are, so a show that later drops off the chart keeps
its history. Each run of classify.py rewrites only the weeks it covered.
"""
import csv, glob, json
from collections import Counter, defaultdict
from datetime import date, datetime
from common import DATA, HERE, TR, write_csv

EP_FIELDS = ["week", "month", "week_start", "show", "apple_id", "publisher", "chart_rank", "is_karnaval",
             "host_platform", "pub_date_tr", "ep_title", "collab_type", "sponsored", "brands", "codes",
             "evidence", "detection", "confidence", "ep_url", "guid"]
EB_FIELDS = ["week", "month", "week_start", "show", "apple_id", "is_karnaval", "pub_date_tr", "ep_title",
             "brand", "sector", "parent", "detection", "ep_url"]


def week_start_of(label):
    y, w = label.split("-W")
    return date.fromisocalendar(int(y), int(w), 1).isoformat()


def main():
    shows = {r["apple_id"]: r for r in csv.DictReader(open(DATA / "shows.csv", encoding="utf-8-sig"))}
    brands = {r["brand"]: r for r in csv.DictReader(open(HERE / "brands.csv", encoding="utf-8-sig"))}

    eps = []
    for f in sorted(glob.glob(str(DATA / "weeks" / "*.csv"))):
        eps.extend(csv.DictReader(open(f, encoding="utf-8-sig")))

    out_eps, out_eb = [], []
    per_show = defaultdict(lambda: {"n": 0, "sp": 0, "brands": Counter()})
    for e in eps:
        sp = e["collab_type"] == "sponsorship"
        ws = week_start_of(e["week"])
        pub = shows.get(e["apple_id"], {}).get("publisher", "")
        out_eps.append({**e, "week_start": ws, "publisher": pub, "sponsored": "yes" if sp else "no",
                        "evidence": (e.get("evidence") or "")[:220]})
        k = per_show[e["apple_id"]]
        k["n"] += 1
        k["sp"] += sp
        if sp:
            for b in filter(None, (x.strip() for x in e["brands"].split(";"))):
                k["brands"][b] += 1
                meta = brands.get(b, {})
                out_eb.append({**e, "week_start": ws, "brand": b,
                               "sector": meta.get("sector") or ("Unknown" if b == "(unnamed)" else "Unclassified"),
                               "parent": meta.get("parent") or b})

    out_shows = []
    for aid, s in shows.items():
        k = per_show.get(aid, {"n": 0, "sp": 0, "brands": Counter()})
        out_shows.append({
            "rank": s["rank"], "show": s["name"], "apple_id": aid, "publisher": s["publisher"],
            "is_karnaval": s["is_karnaval"], "included": s["included"], "language": s["language"],
            "host_platform": s["host_platform"], "fetch_status": s["status"],
            "episodes": k["n"], "sponsored_episodes": k["sp"],
            "sponsored_share": round(k["sp"] / k["n"], 3) if k["n"] else "",
            "top_brands": "; ".join(f"{b} ({n})" for b, n in k["brands"].most_common(5)),
            "last_episode": s["last_episode"], "feed_url": s["feed_url"],
        })
    out_shows.sort(key=lambda r: int(r["rank"]))

    rep = DATA / "report"
    out_eps.sort(key=lambda r: r["pub_date_tr"], reverse=True)
    write_csv(rep / "episodes.csv", out_eps, EP_FIELDS)
    write_csv(rep / "episode_brands.csv", out_eb, EB_FIELDS)
    write_csv(rep / "shows.csv", out_shows)
    # JSON copies for the dashboard (typed numbers/booleans; CSV there splits on every comma)
    def typed(rows, fields, ints=(), floats=(), bools=()):
        res = []
        for r in rows:
            o = {k: r.get(k, "") for k in fields}
            for k in ints:
                o[k] = int(o[k]) if str(o[k]).strip() not in ("", "None") else None
            for k in floats:
                o[k] = float(o[k]) if str(o[k]).strip() not in ("", "None") else None
            for k in bools:
                o[k] = str(o[k]) in ("True", "yes", "true")
            res.append(o)
        return res
    jd = lambda name, rows: json.dump(rows, open(rep / name, "w", encoding="utf-8"), ensure_ascii=False)
    jd("episodes.json", typed(out_eps, EP_FIELDS, ints=("chart_rank",), bools=("is_karnaval",)))
    jd("episode_brands.json", typed(out_eb, EB_FIELDS, bools=("is_karnaval",)))
    jd("shows.json", typed(out_shows, list(out_shows[0]), ints=("rank", "episodes", "sponsored_episodes"),
                           floats=("sponsored_share",), bools=("is_karnaval", "included")))

    weeks = sorted({e["week"] for e in eps})
    log = rep / "run_log.csv"
    row = {"built_at": datetime.now(TR).strftime("%Y-%m-%d %H:%M"), "weeks": f"{weeks[0]}..{weeks[-1]}" if weeks else "",
           "episodes": len(out_eps), "sponsored": sum(r["sponsored"] == "yes" for r in out_eps),
           "brand_rows": len(out_eb), "shows_tracked": sum(1 for s in out_shows if s["included"] == "True")}
    new = not log.exists()
    with open(log, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)
    print(row)


if __name__ == "__main__":
    main()

