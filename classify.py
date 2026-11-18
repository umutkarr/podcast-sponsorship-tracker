"""
Rule pass: label each episode's show notes as sponsorship / review / self_promo / none, and pull
brands, promo codes and promo domains. Then apply the reviewed labels in review_labels.csv.

Usage:  python classify.py
Reads:  data/episodes_raw.csv, brands.csv, review_labels.csv (optional)
Writes: data/episodes.csv                 all episodes in the window, labelled
        data/weeks/<YYYY-Www>.csv         the same, split per ISO week
        data/review_queue.csv             episodes whose label is still 'review' (need a human/Claude look)

collab_type meanings
  sponsorship  a paid brand placement is disclosed or clearly evidenced in the notes
  review       weak evidence only (a code, a brand link, a brand name, a discount); needs review
  self_promo   the show promotes itself (Patreon, YouTube membership, own book/tickets, own network)
  none         nothing found
"""
import csv, re, unicodedata
from collections import defaultdict
from urllib.parse import urlparse
from common import DATA, HERE, extract_links, write_csv

# ---- lexicon ---------------------------------------------------------------
FOLD = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def fold(s):
    return (s or "").translate(FOLD).lower()


def load_brands():
    brands, by_domain, alias_res = [], {}, []
    p = HERE / "brands.csv"
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        b = r["brand"].strip()
        brands.append(r)
        for d in filter(None, (x.strip().lower() for x in r["domains"].split(";"))):
            by_domain[d] = b
        for a in filter(None, (x.strip() for x in r["aliases"].split(";"))):
            # Short or common-word aliases are matched case-sensitively, others case-insensitively
            flags = 0 if len(a) <= 5 else re.I
            alias_res.append((re.compile(r"(?<![\w.@])" + re.escape(a) + r"(?![\w])", flags), b, a))
    return brands, by_domain, alias_res


BRANDS, BY_DOMAIN, ALIAS_RES = load_brands()
CANON = {fold(a.strip()): r["brand"] for r in BRANDS for a in r["aliases"].split(";") if a.strip()}


def canonical(name):
    n = name.strip(" \t\"'“”‘’*⁠⁠​.,:;-")
    if fold(n) in CANON:
        return CANON[fold(n)]
    # "Türkiye İş Bankası", "Volvo Türkiye", "Lilly Türkiye" -> drop the country tag
    m = re.sub(r"(?i)^(?:t[üu]rkiye)\s+|\s+(?:t[üu]rkiye|turkey|tr)$", "", n).strip()
    return CANON.get(fold(m), m or n)


# ---- patterns ----------------------------------------------------------------
# Lines that *offer* ad slots ("Reklam ve iş birlikleri için: mail@...") are boilerplate, not ads.
BOILER = re.compile(
    r"(reklam|i[sş] ?birli[gğ]i?|sponsor\w*)[^\n]{0,40}?(i[cç]in|talep|ileti[sş]im|ba[sş]vuru|ula[sş])"
    r"|(i[cç]in|ileti[sş]im)[^\n]{0,15}(reklam|i[sş] ?birli)"
    r"|reklamc[ıi]l[ıi]k|reklam ver(mek|en)|reklams[ıi]z"
    # network-wide disclaimers ("may contain ads") say nothing about this episode
    r"|(reklam|sponsorluk|tan[ıi]t[ıi]m)[^\n]{0,30}i[çc]erebilir",
    re.I)
GENERIC_DISCLAIMER = re.compile(r"(reklam|sponsorluk|tan[ıi]t[ıi]m)[^\n]{0,30}i[çc]erebilir", re.I)
# The ad-sales contact phrase itself (+ its e-mail). Cut only this segment, because some feeds put
# the real disclosure on the same line: "...için: osb@gmail.com*Bu bölüm "Terappin" hakkında reklam içerir*"
BOILER_SEG = re.compile(
    r"(?:reklam|i[sş] ?birli\w*|sponsorluk)(?:\s*(?:ve|&|/|,)\s*(?:reklam|i[sş] ?birli\w*|sponsorluk|ileti[sş]im))?"
    r"\s+(?:i[cç]in\s*[:：]|i[cç]in\s+(?:ileti[sş]im|ula[sş]\w*|yaz\w*|mail|e-?posta|dm)|talep\w*|ileti[sş]im\w*|ba[sş]vuru\w*)"
    r"[^\n@]{0,25}?(?:[\w.+-]+@[\w-]+\.[\w.]+)?"
    r"|reklamc[ıi]l[ıi]k|reklam ver(?:mek|en)\w*|reklams[ıi]z|#?reklam\s*de[ğg]ildir",
    re.I)
HASHTAG_DISCLOSURE = re.compile(r"#reklam\b|#i[şs] ?birli[ğg]i\b|#sponsorlu\b|#ad\b|#sponsored\b|\bpaid partnership\b", re.I)
NETWORK_LINK = re.compile(r"podbee|podcastbpt\.com|karnaval\.com|omny\.fm|megaphone\.fm/adchoices|medyascope\.tv|poddict", re.I)
NETWORKS = {"podbee", "podbee media", "karnaval", "podcast bpt", "bpt", "poddict", "storytel", "kafa radyo", "medyascope"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")

DISCLOSURE = re.compile(
    r"bu\s+(?:b[öo]l[üu]m(?:de)?|podcast|yay[ıi]n|i[çc]erik|program|seri)\s*,?\s+(?P<brand>[^\n]{1,90}?)\s+"
    r"(?:hakk[ıi]nda\s+)?(?:reklam[ıi]?|tan[ıi]t[ıi]m[ıi]?|i[şs] ?birli[ğg]i)\s+i[çc]er(?:ir|mektedir|iyor)",
    re.I)
DISCLOSURE_LOOSE = re.compile(r"(?:reklam|tan[ıi]t[ıi]m)\s+i[çc]er(?:ir|mektedir|iyor)\b|#reklam\b|#i[şs]birli[ğg]i\b|#sponsorlu\b|#ad\b|#sponsored\b|\bpaid partnership\b", re.I)
SPONSOR_PHRASE = re.compile(
    r"(?P<pre>[^\n]{0,60}?)\s*(?:['’]?(?:n?[ıiuü]n|n?[ıiuü]n))?\s+"
    r"(?:katk[ıi]lar[ıi]yla|katk[ıi]s[ıi]yla|sponsorlu[ğg]unda|i[şs] ?birli[ğg]iyle|i[şs] ?birli[ğg]i\s+ile|deste[ğg]iyle|destekleriyle"
    r"|taraf[ıi]ndan\s+sponsor\s+edil\w*|taraf[ıi]ndan\s+desteklen\w*)\b",
    re.I)
SPONSOR_COLON = re.compile(r"\b(?:(?:ana\s+)?sponsor(?:umuz|u|lar[ıi]m[ıi]z)?\s*[:\-–]|bu b[öo]l[üu]m[üu]n sponsoru(?:\s*[:\-–])?|b[öo]l[üu]m sponsoru(?:muz)?|(?:b[öo]l[üu]m[üu]n|podcast[ıi]n|program[ıi]n)\s+(?:destek[çc]isi|sponsoru)\s*[:\-–]?|sponsored by|presented by)\s*(?P<brand>[^\n,.|]{2,50})", re.I)
SUNAR = re.compile(r"(?:^|[-–:|]\s*)(?P<brand>[\wÇĞİÖŞÜçğıöşü][\w&'’.+\- ]{1,40}?)\s+[Ss]unar\b")
CODE_AFTER = re.compile(r"(?:indirim\s+kodu|promosyon\s+kodu|kupon\s+kodu|kodumuz|kodum|kodun|kodu|kod|code)\s*[:：=]\s*[\"“']?(?P<code>[A-Za-zÇĞİÖŞÜçğıöşü0-9]{3,24})", re.I)
INVISIBLE = re.compile(r"[⁠​‌‍‎‏﻿­]")
CODE_BEFORE = re.compile(
    r"[\"“']?\b(?P<code>[A-ZÇĞİÖŞÜ0-9]{4,24}|[A-Za-zÇĞİÖŞÜçğıöşü]{2,20}\d{2,6})\b[\"”']?\s+"
    r"(?:indirim\s+)?kod(?:u|unu|uyla|u\s+ile|unu\s+kullan|umuz|umuzu|umuzla)\b", re.U)
DISCOUNT = re.compile(r"%\s?\d{1,2}\s*(?:['’]?(?:ye|ya|e|a))?\s*(?:varan\s+)?indirim|\d{1,2}\s?%\s*indirim|indirim(?:li)?\s+fiyat", re.I)
TRACKED = re.compile(r"utm_(?:source|medium|campaign|content)=[^&\s]*(?:influencer|paid|sponsor)|app\.adjust\.com|adj\.st|go\.link|onelink\.me|\bty\.gl\b", re.I)
PAID_UTM = re.compile(r"utm_(?:medium|content|campaign)=[^&\s]*(?:influencer|paid|sponsor)", re.I)
SELF = re.compile(r"patreon|youtube\.com/(?:@[\w.-]+/)?join|kanal[ıi]m[ıi]za?\s+(?:kat[ıi]l|abone)|kreosus|buymeacoffee|bi\.?\s?bilet|biletix|passo\.com|canl[ıi] (?:kay[ıi]t|g[öo]steri)|kitab[ıi]m|podbeemedia\.com|podcastbpt\.com|karnaval\.com|üyelik", re.I)

GENERIC_HOSTS = {"instagram.com", "www.instagram.com", "youtube.com", "www.youtube.com", "youtu.be", "twitter.com",
                 "x.com", "open.spotify.com", "spotify.com", "podcasts.apple.com", "facebook.com", "tiktok.com",
                 "www.tiktok.com", "linktr.ee", "bit.ly", "t.me", "wa.me", "omny.fm", "megaphone.fm",
                 "podbeemedia.com", "www.podbeemedia.com", "podcastbpt.com", "www.podcastbpt.com", "karnaval.com",
                 "www.karnaval.com", "anchor.fm", "creators.spotify.com", "amzn.eu", "amzn.to", "tamadres.com"}
STOP_BRAND = {"bu", "bölüm", "podcast", "reklam", "the", "ve", "ile", "bir", "için"}


def clean_brand(s):
    s = re.sub(r"[⁠​ ]", " ", s or "")
    s = re.sub(r"[\"“”*]|(?<!\w)['‘’]|['‘’](?!\w)", "", s)     # quotes, but keep Gigi's / Levi's
    s = re.sub(r"\s+", " ", s).strip(" .,:;-–")
    s = re.sub(r"(?i)^(?:,?\s*(?:sizlere|size|sizin için)\s+)", "", s)
    s = re.sub(r"['’](?:n?[ıiuü]n|n?[ıiuü]|[ıiuü]n|y?[ae])$", "", s)    # possessive/dative suffixes
    return s.strip()


def trailing_proper(pre):
    """'… yeni sezonu Akbank Wings' -> 'Akbank Wings': the run of capitalised tokens at the end."""
    toks = re.findall(r"[\w&.+'’-]+", pre)
    run = []
    for t in reversed(toks):
        if t[:1].isupper() or t[:1].isdigit() or (run and t in ("&", "ve")):
            run.insert(0, t)
        else:
            break
    run = run[-8:]
    while run and run[0] in ("&", "ve"):
        run.pop(0)
    return clean_brand(" ".join(run))


def leading_proper(s):
    """'Axess’in 25. yılına özel…' -> 'Axess'; 'Türkiye’nin lider … Paribu' -> 'Türkiye' is avoided by
    skipping generic lead words. Takes the run of capitalised tokens at the start."""
    toks = re.findall(r"[\w&.+'’-]+", s or "")
    while toks and fold(toks[0]) in ("turkiye'nin", "türkiye’nin", "turkiyenin", "the", "bu"):
        toks.pop(0)
    run = []
    for t in toks:
        if t[:1].isupper() or (run and t in ("&", "+")):
            run.append(t)
            if re.search(r"['’]\w+$", t):      # possessive ends the name: Axess’in
                break
        else:
            break
    return clean_brand(" ".join(run[:6]))


def host_of(u):
    try:
        h = urlparse(u if "://" in u else "http://" + u).netloc.lower()
    except ValueError:
        return ""
    return h.split(":")[0]


def domain_brand(h):
    if not h:
        return None
    parts = h.split(".")
    for i in range(len(parts) - 1):
        cand = ".".join(parts[i:])
        if cand in BY_DOMAIN:
            return BY_DOMAIN[cand]
    return None


def classify(title, text, links=None):
    text = INVISIBLE.sub("", unicodedata.normalize("NFC", text or ""))
    title = INVISIBLE.sub("", unicodedata.normalize("NFC", title or ""))
    links = [INVISIBLE.sub("", u) for u in (links if links is not None else extract_links(text))]
    links = [u for u in links if not NETWORK_LINK.search(u)]     # e.g. podbee.onelink.me = network app
    body = BOILER_SEG.sub(" ", GENERIC_DISCLAIMER.sub(" ", text))

    signals, evidence = [], []
    # Brands by evidence tier. An explicit "Bu bölüm X hakkında reklam içerir" names the advertiser,
    # so when it exists the other tiers (phrases, links) are not added — they are often ad copy
    # ("İş Bankası, Orman Genel Müdürlüğü ve TEMA Vakfı işbirliğiyle") or leftover links.
    tiers = {"disclosure": [], "phrase": [], "link": [], "mention": []}

    def add_brand(b, tier, split=False):
        parts = re.split(r"\s*(?:,|&|\bve\b|\band\b)\s*", b) if split else [b]
        for p in parts:
            p = canonical(clean_brand(p))
            if p and fold(p) not in STOP_BRAND and fold(p) not in NETWORKS and 2 <= len(p) <= 60 \
                    and p not in tiers[tier]:
                tiers[tier].append(p)

    for m in DISCLOSURE.finditer(body):
        signals.append("disclosure")
        evidence.append(m.group(0)[:160])
        add_brand(m.group("brand"), "disclosure", split=True)
    if not signals and DISCLOSURE_LOOSE.search(body):
        signals.append("disclosure_loose")
        evidence.append(DISCLOSURE_LOOSE.search(body).group(0))
    for m in SPONSOR_PHRASE.finditer(body + "\n" + title):
        b = trailing_proper(m.group("pre"))
        if b:
            signals.append("sponsor_phrase")
            evidence.append(m.group(0).strip()[:160])
            add_brand(b, "phrase", split=True)
    for m in SPONSOR_COLON.finditer(body):
        b = leading_proper(m.group("brand"))
        if b:
            signals.append("sponsor_phrase")
            evidence.append(m.group(0)[:160])
            add_brand(b, "phrase")
    m = SUNAR.search(title)
    if m and fold(clean_brand(m.group("brand"))) not in NETWORKS:
        signals.append("sunar_title")
        evidence.append(title[:160])
        add_brand(m.group("brand"), "phrase")

    codes = []
    for rx in (CODE_AFTER, CODE_BEFORE):
        for m in rx.finditer(body):
            c = m.group("code")
            if re.search(r"\d", c) or (c.isupper() and len(c) >= 5):
                if c not in codes:
                    codes.append(c)
    if codes:
        signals.append("discount_code")
        evidence.append("code " + ", ".join(codes))
    if DISCOUNT.search(body):
        signals.append("discount")

    promo_domains, link_brands = [], []
    for u in links:
        h = host_of(u)
        hb = h[4:] if h.startswith("www.") else h
        b = domain_brand(hb)
        if b:
            link_brands.append(b)
            promo_domains.append(hb)
        elif hb and hb not in GENERIC_HOSTS and not hb.endswith((".fm", "podbee.com")) and TRACKED.search(u):
            promo_domains.append(hb)
    if link_brands:
        signals.append("brand_link")
        for b in link_brands:
            add_brand(b, "link")
    brands = tiers["disclosure"] or list(dict.fromkeys(tiers["phrase"] + tiers["link"]))
    if any(TRACKED.search(u) for u in links):
        signals.append("tracked_link")
    if any(PAID_UTM.search(u) for u in links):
        signals.append("paid_utm")
        for u in links:
            if PAID_UTM.search(u):
                h = host_of(u)
                promo_domains.append(h[4:] if h.startswith("www.") else h)

    mention = []
    for rx, b, alias in ALIAS_RES:
        if rx.search(body) or rx.search(title):
            mention.append(b)
    if mention and not brands:
        signals.append("brand_mention")

    strong = {"disclosure", "sponsor_phrase", "sunar_title"}
    s = set(signals)
    hashtag = bool(HASHTAG_DISCLOSURE.search(body))
    if s & strong or "disclosure_loose" in s and (codes or s & {"brand_link", "paid_utm"} or (hashtag and mention)):
        # a bare "reklam içerir" plus a brand *mention* is not enough: brands are often the topic
        # (Netflix series, Amazon rainforest) under a network-wide "Bu podcast reklam içermektedir"
        ctype, conf = "sponsorship", "high"
    elif codes and (s & {"discount", "brand_link", "tracked_link"} or mention):
        ctype, conf = "sponsorship", "medium"
    elif s & {"brand_link", "paid_utm"}:
        # a link to a brand already known as a podcast advertiser, or a paid/influencer UTM link
        ctype, conf = "sponsorship", "medium"
    elif s & {"discount_code", "brand_link", "disclosure_loose", "tracked_link", "brand_mention"} or \
            ("discount" in s and mention):
        ctype, conf = "review", "low"
    elif SELF.search(body) or SELF.search(" ".join(links)):
        ctype, conf = "self_promo", "high"
    else:
        ctype, conf = "none", "high"

    if ctype in ("sponsorship", "review") and not brands:
        brands = list(dict.fromkeys(mention))
    return {
        "collab_type": ctype, "confidence": conf,
        "signals": ";".join(dict.fromkeys(signals)),
        "brands": "; ".join(brands),
        "codes": "; ".join(codes),
        "promo_domains": "; ".join(dict.fromkeys(promo_domains)),
        "evidence": " | ".join(dict.fromkeys(evidence))[:400],
    }


# ---- review labels --------------------------------------------------------------
def load_reviews():
    p = HERE / "review_labels.csv"
    if not p.exists():
        return {}
    return {(r["apple_id"], r["guid"]): r for r in csv.DictReader(open(p, encoding="utf-8-sig"))}


OUT_FIELDS = ["week", "month", "show", "apple_id", "chart_rank", "is_karnaval", "host_platform",
              "pub_date_tr", "ep_title", "ep_type", "duration_min", "collab_type", "brands", "codes",
              "promo_domains", "evidence", "confidence", "detection", "signals", "ep_url", "guid",
              "description"]


def main():
    eps = list(csv.DictReader(open(DATA / "episodes_raw.csv", encoding="utf-8-sig")))
    reviews = load_reviews()
    out, queue = [], []
    for e in eps:
        r = classify(e["ep_title"], e["description"], e["links"].split())
        row = {**e, **r, "detection": "rule"}
        rv = reviews.get((e["apple_id"], e["guid"]))
        if rv:
            row.update({"collab_type": rv["collab_type"], "brands": rv["brands"],
                        "codes": rv.get("codes") or row["codes"], "detection": "review",
                        "confidence": "reviewed"})
            if rv.get("note"):
                row["evidence"] = (rv["note"] + " | " + row["evidence"])[:400]
        if row["collab_type"] == "review":
            queue.append(row)
        out.append(row)

    write_csv(DATA / "episodes.csv", out, OUT_FIELDS)
    by_week = defaultdict(list)
    for r in out:
        by_week[r["week"]].append(r)
    for w, rows in by_week.items():
        write_csv(DATA / "weeks" / f"{w}.csv", rows, OUT_FIELDS)
    write_csv(DATA / "review_queue.csv", queue, OUT_FIELDS)

    from collections import Counter
    c = Counter(r["collab_type"] for r in out)
    print(f"{len(out)} episodes · " + " · ".join(f"{k} {v}" for k, v in c.most_common()))
    print(f"review queue: {len(queue)} → data/review_queue.csv")


if __name__ == "__main__":
    main()
