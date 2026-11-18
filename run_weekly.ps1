# Weekly sponsorship tracker run. Run on Monday (Turkey time) to add last week.
#   powershell -File run_weekly.ps1            # adds the last complete ISO week
#   powershell -File run_weekly.ps1 -Weeks 8   # backfill / re-label the last 8 weeks
param([int]$Weeks = 1)
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$t0 = Get-Date
python fetch_chart.py;            if ($LASTEXITCODE) { throw "fetch_chart failed" }
python fetch_feeds.py --weeks $Weeks; if ($LASTEXITCODE) { throw "fetch_feeds failed" }
python classify.py;               if ($LASTEXITCODE) { throw "classify failed" }
python build_report.py;           if ($LASTEXITCODE) { throw "build_report failed" }
"Done in {0:N0}s. Check data\review_queue.csv - label anything there in review_labels.csv, then re-run classify.py + build_report.py." -f ((Get-Date) - $t0).TotalSeconds
