# Weekly Tracker — disclosed podcast sponsorships, Apple Podcasts Türkiye Top 100

PoC built 2026-11-18. Dashboard: https://claude.ai/artifact/HmAj1BtcKnz5t8XNMttuzz

## Weekly run — automated

A cloud routine runs every Monday 09:00 Turkey time (06:00 UTC) and follows `ROUTINE.md`: pipeline,
review queue, new brands, report, dashboard upload, commit to GitHub. Manage it at
https://claude.ai/code/routines/trig_01JH3YfC5KywcxWz6r6VDu63. After a run, `git pull` before working locally.

## Manual run (Monday, Turkey time)

```powershell
powershell -ExecutionPolicy Bypass -File run_weekly.ps1          # adds last complete ISO week
powershell -ExecutionPolicy Bypass -File run_weekly.ps1 -Weeks 8 # backfill / relabel 8 weeks
```

Then:
1. Open `data\review_queue.csv`. For each row decide sponsorship / self_promo / none, add a line to
   `review_labels.csv` (apple_id, guid, collab_type, brands, note), and rerun `python classify.py; python build_report.py`.
2. New brand names: add them to `brands.csv` (canonical name, aliases, domains, sector, parent).
3. Upload `data\report\episodes.json`, `episode_brands.json`, `shows.json` to the dashboard
   (ask Claude: "update the sponsorship tracker dashboard with this week's files").

## Pipeline

| Step | Script | Output |
|---|---|---|
| Chart snapshot | `fetch_chart.py` | `data/chart/<YYYY-Www>.csv` — Apple chart feed + iTunes lookup (`feed_overrides.csv` for missing feed URLs) |
| Feeds | `fetch_feeds.py --weeks N` | `data/raw/<apple_id>/<date>.xml.gz`, `data/shows.csv`, `data/episodes_raw.csv` (Turkish shows; `language_overrides.csv`) |
| Labels | `classify.py` | `data/episodes.csv`, `data/weeks/<week>.csv`, `data/review_queue.csv` |
| Report | `build_report.py` | `data/report/*.json|csv`, `data/report/run_log.csv` |
| Accuracy | `backtest.py` | `data/backtest_by_show.csv`, `data/backtest_errors.csv` (vs hand-labelled `../<Show>/episodes.csv`) |

Rules: week = ISO Mon–Sun in UTC+3; a week belongs to the month of its Thursday. Weeks already in
`data/weeks/` stay as they are, so a show that leaves the chart keeps its history.

## What counts as sponsored (classify.py)

High: "Bu bölüm/podcast X hakkında reklam içerir/içermektedir", "X iş birliğiyle / katkılarıyla / sponsorluğunda /
tarafından sponsor edilmiştir", "Bölümün sponsoru/destekçisi X", "X Sunar" in the title, `#işbirliği`/`#reklam` with a brand.
Medium: promo code + discount/brand link, a link to a known advertiser domain (`brands.csv`), a paid/influencer UTM link.
Ignored: network disclaimers ("reklam ve sponsorluk içerebilir"), ad-sales contact lines, network app links (podbee.onelink.me).

**Blind spot:** dynamically inserted ads and undisclosed host reads never appear in show notes (e.g. Karnaval,
Podbee shows). Numbers are a floor. Audio-level detection is the separate `podcast-rss-ad` (podscan) project.

## Known issues
- Apple's chart endpoint returns intermittent 504s — `fetch_chart.py` retries with backoff.
- GÖNÜL SADASI feed (erkamradyo.com) returns HTTP 500.
- Backfilled weeks use the W47 chart's show list (no historical chart snapshots before the first run).
- Python writes from the Bash tool did not persist in earlier sessions — run via PowerShell.
