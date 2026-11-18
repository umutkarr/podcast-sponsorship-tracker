"""
One-off: seed brands.csv from the hand-labelled teardown CSVs (../<Show>/episodes.csv).
After seeding, brands.csv is maintained by hand (canonical name, aliases, domains, sector).

Usage: python seed_brands.py    (refuses to overwrite an existing brands.csv)
"""
import csv, collections, glob
from common import HERE, write_csv

GENERIC_DOMAINS = {
    "instagram.com", "youtube.com", "bit.ly", "open.spotify.com", "tiktok.com", "podcastbpt.com",
    "app.adjust.com", "adj.st", "ld9m.adj.st", "ty.gl", "trendyol.com", "hepsiburada.com",
    "amazon.com.tr", "fnb.mn", "run.mlink.com.tr", "go.link", "linktr.ee", "x.com", "twitter.com",
}
# Hand merges of label variants -> canonical brand
MERGE = {
    "LaVita": "Lavita", "Samsung Galaxy S24": "Samsung", "Vodafone Business": "Vodafone",
    "Vodafone FreeZone": "Vodafone", "Garanti BBVA Emeklilik": "Garanti BBVA", "Piri Guide": "Piri",
    "Türkiye Petroller i": "Türkiye Petrolleri", "Domino s": "Domino's", "Akbank": "Akbank",
    "33 Akbank Caz Festivali": "Akbank Sanat",
}
EXTRA_DOMAINS = {"Pegasus": ["flypgs.com"], "Eczacıbaşı": ["evital.com.tr"], "Akbank Wings": ["wingscard.com.tr"],
                 "Fizy": ["fizy.com", "fizy.in"], "Turkcell TV+": ["tvplus.com.tr"]}
FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def fold(s):
    return "".join(ch for ch in s.translate(FOLD).lower() if ch.isalnum())


def main():
    out = HERE / "brands.csv"
    if out.exists():
        raise SystemExit("brands.csv exists; edit it by hand")
    doms = collections.defaultdict(collections.Counter)
    count = collections.Counter()
    for f in glob.glob(str(HERE.parent / "*" / "episodes.csv")):
        for r in csv.DictReader(open(f, encoding="utf-8-sig")):
            if r.get("collab_type") != "sponsorship":
                continue
            bs = [MERGE.get(b.strip(), b.strip()) for b in (r.get("collab_brands") or "").split(";") if b.strip()]
            ds = [d.strip().lower() for d in (r.get("promo_domains") or "").split(";") if d.strip()]
            for b in bs:
                if "," in b:          # multi-brand cells like "Allianz Türkiye, UNDP, Habitat"
                    continue
                count[b] += 1
                if len(bs) == 1:
                    for d in ds:
                        if d not in GENERIC_DOMAINS:
                            doms[b][d] += 1
    rows = []
    for b, n in count.most_common():
        aliases = sorted({k for k, v in MERGE.items() if v == b} | {b})
        # keep a domain only if it carries a piece of the brand name (labels list every domain in a
        # description, so co-occurrence alone attaches e.g. terappin.com to Cambly)
        toks = [fold(t) for a in aliases for t in a.replace("-", " ").split() if len(fold(t)) >= 4]
        keep = [d for d, _ in doms[b].most_common() if any(t in fold(d) for t in toks)]
        keep += EXTRA_DOMAINS.get(b, [])
        rows.append({"brand": b, "aliases": ";".join(aliases),
                     "domains": ";".join(dict.fromkeys(keep)),
                     "sector": "", "parent": "", "seen_in_labels": n})
    write_csv(out, rows)
    print(f"wrote {out} with {len(rows)} brands")


if __name__ == "__main__":
    main()
