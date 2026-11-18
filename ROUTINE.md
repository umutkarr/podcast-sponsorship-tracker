# Weekly routine — instructions for the scheduled cloud run

Runs every Monday 09:00 Europe/Istanbul (06:00 UTC). Goal: add last week (Mon–Sun, UTC+3) to the
sponsorship tracker and refresh the dashboard https://claude.ai/artifact/HmAj1BtcKnz5t8XNMttuzz.
Read README.md for what each script does. Work from the repo root.

## 1. Run the pipeline
```bash
python -m pip install -q feedparser requests   # plain `pip` installs into another interpreter here
python fetch_chart.py          # retries Apple's flaky chart endpoint by itself
python fetch_feeds.py --weeks 1
python classify.py
```
If `fetch_chart.py` still fails after its retries, stop: report the error, change nothing, commit nothing.
A few feeds failing is normal (GÖNÜL SADASI returns HTTP 500); more than 10 failures → report and stop.

## 2. Review queue
Open `data/review_queue.csv`. For each row read `description`, `ep_title` and `evidence` and decide:
- `sponsorship` — a third-party brand is paid/promoted in this episode (disclosure, code, advertiser link). Name the brand(s).
- `self_promo` — the show/host/network promotes itself (own course, book, tickets, Patreon, network app).
- `none` — the brand is only a topic, a guest's name, or editorial content.
Append one line per row to `review_labels.csv`
(`apple_id,guid,show,collab_type,brands,codes,note,reviewed_by,reviewed_on`, reviewed_by = `routine`, date = today),
quoting fields with commas. Then rerun `python classify.py` — the queue must be empty.

Also sweep last week's `none` rows in `data/episodes.csv` for missed ad wording (`indirim`, `kod`, `sponsor`,
`reklam içer`, `iş birliği`, `destekçisi`, `%NN`). Network disclaimers like "reklam ve sponsorluk içerebilir" are
not ads. Label any real miss in `review_labels.csv` the same way and rerun `classify.py`.
Do NOT edit classify.py rules in the routine — list suspected rule gaps in the summary instead.

## 3. Brands
For every sponsored brand of the new week not in `brands.csv` (column `brand` or `aliases`):
- if it is a spelling variant of an existing brand, add it to that row's `aliases`;
- otherwise add a row: brand, aliases (= brand), domains (advertiser domain if a link shows it), sector (one of the
  sectors already used in the file; `Unclassified` if unsure — do not guess), parent (if obvious), seen_in_labels 0.
Rerun `python classify.py` after editing brands.csv.

## 4. Report
```bash
python build_report.py
```
Check `data/report/run_log.csv`'s new row: the week range should end with last week.

## 5. Update the dashboard (Artifact tools)
Upload `data/report/episodes.json`, `episode_brands.json`, `shows.json` to the dashboard artifact as assets
(Artifact publish with `url` = the dashboard, `asset: true`). Then with ArtifactData read `datasets/episodes`,
`datasets/episode_brands`, `datasets/shows` and `update` each (pinned to the version read) with the new
`source.url` (`/_blob/<id>` from the upload) and `updated: {at: <output of `date -u +%Y-%m-%dT%H:%M:%SZ`>, by: "Weekly routine, <week>"}` (real UTC, not Turkey time).
Only after all three point at the new files, delete the three old assets (their ids are in the old `source.url`s).
If a delete is refused, do not retry or work around it: list the leftover asset ids in the summary (they are
unreferenced and harmless; the owner removes them later).
Do not change `files/index.html`, `dash/meta` or `dash/params`.
If the Artifact tools are not available in this session, skip step 5 and say so in the summary.

## 6. Commit
Commit everything changed (data/, review_labels.csv, brands.csv) with message
`weekly: <week> — <n> sponsored episodes, <k> brands`, where n and k are that week's own counts (not the
all-weeks totals in run_log.csv), and push to the default branch
(if pushing there is refused, push a branch `weekly/<week>` instead and say so).

## 7. Summary (final message)
Week, episodes, sponsored episodes, brands, new brands, top brand (n, share of sponsored, share of all),
review decisions made, brands added, feed failures, suspected rule gaps, and whether the dashboard was updated.
