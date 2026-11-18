"""
Back-test the rule pass against the hand-labelled teardown CSVs (../<Show>/episodes.csv).

Usage:  python backtest.py [--since 2024-01-01] [--errors 40]
Writes: data/backtest_by_show.csv, data/backtest_errors.csv

Positive = hand label 'sponsorship' or 'promo_link'. Rows with no hand label are skipped.
'flagged' = rule says sponsorship OR review (what a reviewer would see).
"""
import argparse, csv, glob, os, sys
from collections import defaultdict
from classify import classify, canonical, fold
from common import DATA, HERE, write_csv

sys.stdout.reconfigure(encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="")
    ap.add_argument("--errors", type=int, default=60)
    a = ap.parse_args()

    per = defaultdict(lambda: defaultdict(int))
    errors = []
    for f in sorted(glob.glob(str(HERE.parent / "*" / "episodes.csv"))):
        show = os.path.basename(os.path.dirname(f))
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            lab = (r.get("collab_type") or "").strip()
            if not lab or (a.since and r.get("date", "") < a.since):
                continue
            pred = classify(r.get("title", ""), r.get("description", ""))
            # promo_link = a brand promotion link the labeller kept apart; in OSB these carry the same
            # "X hakkında reklam içerir" disclosure, so for the tracker they are paid placements
            pos = lab in ("sponsorship", "promo_link")
            sp = pred["collab_type"] == "sponsorship"
            fl = pred["collab_type"] in ("sponsorship", "review")
            k = per[show]
            k["n"] += 1
            k["pos"] += pos
            k["tp"] += pos and sp
            k["fp"] += (not pos) and sp
            k["fn"] += pos and not sp
            k["flag_tp"] += pos and fl
            k["flag_fp"] += (not pos) and fl
            if pos and sp:
                truth = {fold(canonical(b)) for b in (r.get("collab_brands") or "").split(";") if b.strip()}
                got = {fold(b) for b in pred["brands"].split("; ") if b}
                ok = bool(truth & got) or any(t in g or g in t for t in truth for g in got if len(g) >= 3)
                k["brand_ok"] += ok
                if not ok:
                    errors.append({"kind": "brand_mismatch", "show": show, "date": r.get("date", ""),
                                   "label": lab, "label_brands": r.get("collab_brands", ""),
                                   "pred": pred["collab_type"], "pred_brands": pred["brands"],
                                   "signals": pred["signals"], "title": r.get("title", ""),
                                   "description": (r.get("description") or "")[:700]})
            elif pos != sp:
                errors.append({"kind": "FN" if pos else "FP", "show": show, "date": r.get("date", ""),
                               "label": lab, "label_brands": r.get("collab_brands", ""),
                               "pred": pred["collab_type"], "pred_brands": pred["brands"],
                               "signals": pred["signals"], "title": r.get("title", ""),
                               "description": (r.get("description") or "")[:700]})

    rows, tot = [], defaultdict(int)
    for show, k in per.items():
        for x, v in k.items():
            tot[x] += v
        rows.append({"show": show, **metrics(k)})
    rows.append({"show": "ALL", **metrics(tot)})
    write_csv(DATA / "backtest_by_show.csv", rows)
    write_csv(DATA / "backtest_errors.csv", errors)
    for r in rows:
        print(f"{r['show'][:28]:28} n={r['n']:5} pos={r['pos']:4} tp={r['tp']:4} fp={r['fp']:3} fn={r['fn']:3} "
              f"P={r['precision']} R={r['recall']} flagR={r['flag_recall']} flagFP={r['flag_fp']} brandOK={r['brand_acc']}")
    print(f"\nerrors: {len(errors)} → data/backtest_errors.csv")
    for e in errors[:a.errors]:
        print(f"[{e['kind']}] {e['show']} {e['date'][:10]} label={e['label']}:{e['label_brands']} "
              f"pred={e['pred']}:{e['pred_brands']} sig={e['signals']}\n    {e['description'][:260]!r}")


def metrics(k):
    tp, fp, fn = k["tp"], k["fp"], k["fn"]
    f = lambda x: f"{x:.2f}" if x is not None else "-"
    return {"n": k["n"], "pos": k["pos"], "tp": tp, "fp": fp, "fn": fn,
            "precision": f(tp / (tp + fp)) if tp + fp else "-",
            "recall": f(tp / (tp + fn)) if tp + fn else "-",
            "flag_recall": f(k["flag_tp"] / k["pos"]) if k["pos"] else "-",
            "flag_fp": k["flag_fp"],
            "brand_acc": f(k["brand_ok"] / tp) if tp else "-"}


if __name__ == "__main__":
    main()
