#!/usr/bin/env python3
"""Affiliate links: which articles and social posts carry an affiliate link, and which don't.

Writes 9nthdimension/affiliates.json for the dashboard's "Affiliate links" section.
Free: it only reads each brand's public website, plus Metricool posts Claude saves.

Two parts, each updates its own half of affiliates.json and keeps the other half:

  python3 _hub/collect_affiliates.py articles
      Reads every site's sitemap.xml (plus the published URLs in 9nthdimension/articles.json),
      opens each article page and lists the affiliate links in the article body.
      Runs in GitHub Actions: workflow "Refresh affiliate links" (affiliates.yml), manual only.
      Links that sit on nearly every page of a site (menus, footers, sidebars) are ignored,
      so a header shop link doesn't make every article look covered.

  python3 _hub/collect_affiliates.py social BRAND_ID=posts.json [BRAND_ID=more.json ...]
      Reads Metricool planner posts (the JSON Metricool's getScheduledPosts returns, which
      includes published posts) saved by Claude, and checks each post's caption, first comment
      and Pinterest link. Metricool's API needs a paid plan, so Claude refreshes this half
      through the Metricool connector when asked to refresh the dashboard.

Add a network or a site: edit PROGRAMS or SITES below.
"""
import json, re, sys, html, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "9nthdimension/affiliates.json"
PT = ZoneInfo("America/Los_Angeles")
UA = "Mozilla/5.0 (compatible; 9nth-dimension-dashboard/1.0; +https://rogeniecordero.com/)"
MAX_PAGES = 400          # per site
SITEWIDE = 0.6           # a link on >= 60% of a site's pages is a menu/footer link, not the article's

# Brand websites. Sitemaps are read first; articles.json adds anything a sitemap misses.
SITES = {
    "9nth Dimension": ["https://9nthdimension.com"],
    "Natal Notes": ["https://mynatalnotes.com"],
    "ÆTAS": ["https://aetasliveforever.com"],
    "Tibi Mundum": ["https://tibimundum.com"],
    "Computatio": ["https://computatio.io"],
    "BookByte": ["https://bookbytellc.com"],
    "Purogé": ["https://puroge.com"],
    "Pinoy Mobile Mechanic": ["https://pinoymobilemechanic.com"],
    "Intelligentia Antiqua": ["https://intelligentiaantiqua.com"],
    "Satsplain": ["https://satsplain.com"],
}
# Metricool brand id -> dashboard brand.
METRICOOL = {
    2896902: "ÆTAS", 6431526: "thatmommatho", 6431543: "Computatio", 6498271: "9nth Dimension",
    6757880: "Tibi Mundum", 6804322: "rojhxoxo", 7263055: "Natal Notes", 8298669: "Purogé",
    8658724: "Satsplain", 8660300: "Intelligentia Antiqua",
}
# Pages that are never articles.
SKIP_PATH = re.compile(r"^/?$|/(tag|tags|category|categories|author|authors|page|search|feed|rss|about|contact|"
                       r"privacy|privacy-policy|terms|disclosure|disclaimer|cookie|legal|404|login|cart|checkout|"
                       r"account|subscribe|thank-you|thanks)(/|$)|\.(xml|pdf|jpe?g|png|webp|gif|svg|txt)$", re.I)

# Affiliate programs, matched on the link's host (suffix) and/or query.
PROGRAMS = [
    ("Amazon", r"(^|\.)amazon\.[a-z.]+$", "tag"),
    ("Amazon", r"(^|\.)(amzn\.to|amzn\.eu|amzn\.asia|a\.co)$", None),
    ("ShareASale", r"(^|\.)(shareasale\.com|shrsl\.com)$", None),
    ("Awin", r"(^|\.)(awin1\.com|awin\.com)$", None),
    ("CJ", r"(^|\.)(anrdoezrs\.net|jdoqocy\.com|tkqlhce\.com|dpbolvw\.net|kqzyfj\.com|emjcd\.com|qksrv\.net)$", None),
    ("Rakuten", r"(^|\.)(linksynergy\.com|click\.linksynergy\.com)$", None),
    ("Impact", r"(^|\.)([a-z0-9-]+\.(sjv\.io|pxf\.io|ojrq\.net|evyy\.net|7eer\.net|i3f2\.net|ijrn\.net|mvnh\.net))$", None),
    ("Skimlinks", r"(^|\.)(go\.skimresources\.com|go\.redirectingat\.com)$", None),
    ("LTK", r"(^|\.)(liketk\.it|rstyle\.me|shopltk\.com)$", None),
    ("ShopMy", r"(^|\.)(shopmy\.us|shop-links\.co)$", None),
    ("Howl", r"(^|\.)(howl\.me|howl\.link)$", None),
    ("Geniuslink", r"(^|\.)geni\.us$", None),
    ("Partnerize", r"(^|\.)prf\.hn$", None),
    ("ClickBank", r"(^|\.)hop\.clickbank\.net$", None),
    ("Walmart", r"(^|\.)goto\.walmart\.com$", None),
    ("Target", r"(^|\.)goto\.target\.com$", None),
    ("Travelpayouts", r"(^|\.)(tp\.media|tpm\.lv|tpo\.gg|c\d+\.travelpayouts\.com)$", None),
    ("Booking.com", r"(^|\.)booking\.com$", "aid"),
    ("GetYourGuide", r"(^|\.)getyourguide\.[a-z.]+$", "partner_id"),
    ("Viator", r"(^|\.)viator\.com$", "pid"),
    ("Klook", r"(^|\.)klook\.com$", "aid"),
    ("Agoda", r"(^|\.)agoda\.com$", "cid"),
    ("Expedia", r"(^|\.)expedia\.com$", "affcid"),
    ("SafetyWing", r"(^|\.)safetywing\.com$", "referenceID"),
    ("iHerb", r"(^|\.)iherb\.com$", "rcode"),
    ("Bookshop.org", r"(^|\.)bookshop\.org$", None),   # affiliate when the path starts /a/
    ("Etsy", r"(^|\.)etsy\.com$", None),               # affiliate when utm_medium=affiliate
]
# Query keys that mark an affiliate link on any shop.
GENERIC_KEYS = {"aff", "aff_id", "affid", "affiliate", "affiliate_id", "a_aid", "rfsn", "sca_ref", "irclickid",
                "ranmid", "ransiteid", "awc", "clickref", "partner", "partnerid", "via", "ref_id", "refid"}
SHORTENERS = re.compile(r"(^|\.)(bit\.ly|tinyurl\.com|t\.co|ow\.ly|rebrand\.ly|linktr\.ee|beacons\.ai|stan\.store|"
                        r"lnk\.bio|tap\.bio|msha\.ke|komi\.io)$")
DISCLOSURE = re.compile(r"#ad\b|#affiliate|#sponsored|affiliate link|as an amazon associate|earn (a )?(small )?commission|"
                        r"commissions? (on|from) qualifying|paid partnership|may earn", re.I)
LINK_IN_BIO = re.compile(r"link (is )?in (my |our )?bio|link in profile|shop (my|the) (bio|storefront)|tap the product tag", re.I)
MENTIONS_SHOP = re.compile(r"\bon amazon\b|amazon storefront|\bshop (it|this|the look)\b|is linked\b", re.I)
# Networks where a post can carry a clickable link (caption, description or first comment).
LINKABLE = {"Facebook", "YouTube", "Pinterest", "LinkedIn", "X"}
NET_NAME = {"tiktok": "TikTok", "youtube": "YouTube", "linkedin": "LinkedIn", "twitter": "X", "gmb": "Google Business"}
URL_RE = re.compile(r"https?://[^\s\"'<>)\]]+", re.I)


def classify(url):
    """Return {program, tag?} if url is an affiliate link, {program:None, why} if it is a shop link
    without an affiliate code, or None for an ordinary link."""
    try:
        u = urllib.parse.urlsplit(url.strip().rstrip(".,;!"))
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if not host:
        return None
    q = {k.lower(): v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
    for name, pat, key in PROGRAMS:
        if not re.search(pat, host):
            continue
        if name == "Amazon" and key is None:
            return {"program": "Amazon", "tag": None, "short": True}
        if name == "Bookshop.org":
            return {"program": name} if u.path.startswith("/a/") else {"program": None, "shop": name, "why": "Bookshop.org link without your affiliate ID"}
        if name == "Etsy":
            return {"program": name} if q.get("utm_medium") == "affiliate" else None
        if key:
            val = q.get(key.lower())
            if val:
                return {"program": name, "tag": val}
            if name == "Amazon" and re.search(r"/(dp|gp/product|stores|shop)/", u.path):
                return {"program": None, "shop": "Amazon", "why": "Amazon link has no affiliate tag"}
            if name == "Amazon":
                return None   # e.g. Amazon author page or KDP help link
            return {"program": None, "shop": name, "why": f"{name} link without your affiliate ID"}
        return {"program": name}
    hit = GENERIC_KEYS & set(q)
    if hit:
        return {"program": "Other", "tag": f"{sorted(hit)[0]}={q[sorted(hit)[0]]}"}
    if SHORTENERS.search(host):
        return {"program": None, "shop": host, "why": f"Short link ({host}) — can't tell if it's an affiliate link", "unknown": True}
    return None


def summarize(urls):
    """Affiliate links found, plus issues (e.g. an Amazon product link with no tag)."""
    links, issues, seen = [], [], set()
    for url in urls:
        url = html.unescape(url).strip().rstrip(".,;!")
        if url in seen:
            continue
        seen.add(url)
        c = classify(url)
        if not c:
            continue
        if c.get("program"):
            links.append({"program": c["program"], "url": url, **({"tag": c["tag"]} if c.get("tag") else {})})
        else:
            issues.append(c["why"])
    return links, sorted(set(issues))


# ---------------------------------------------------------------- articles (live websites)
def get(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,application/xml;q=0.9,*/*;q=0.8"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.geturl(), r.read(3_000_000).decode(r.headers.get_content_charset() or "utf-8", "replace")


def sitemap_urls(site):
    """Every page URL in the site's sitemap (follows sitemap indexes)."""
    starts = ["/sitemap.xml", "/sitemap-index.xml", "/sitemap_index.xml"]
    try:   # robots.txt names the sitemap when it lives somewhere else
        _, robots = get(site + "/robots.txt")
        starts = [urllib.parse.urlsplit(u).path for u in re.findall(r"(?im)^sitemap:\s*(\S+)", robots)] + starts
    except Exception:
        pass
    for start in dict.fromkeys(starts):
        out, todo, done = [], [site + start], set()
        while todo and len(done) < 25:
            sm = todo.pop(0)
            if sm in done:
                continue
            done.add(sm)
            try:
                _, x = get(sm)
            except Exception:
                continue
            locs = [html.unescape(l) for l in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", x)]
            if "<sitemapindex" in x:
                todo += locs
            else:
                out += locs
        if out:
            return list(dict.fromkeys(out))
    return []


def body_of(page):
    """The article's own content: <article>, else <main>, else <body>; menus and footers removed."""
    for tag in ("article", "main", "body"):
        m = re.search(rf"<{tag}\b[^>]*>(.*)</{tag}>", page, re.S | re.I)
        if m:
            b = m.group(1)
            break
    else:
        b = page
    b = re.sub(r"<(script|style|noscript|template)\b.*?</\1>", " ", b, flags=re.S | re.I)
    return re.sub(r"<(nav|header|footer)\b.*?</\1>", " ", b, flags=re.S | re.I)


def page_title(page):
    for pat in (r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)', r"<h1\b[^>]*>(.*?)</h1>", r"<title>(.*?)</title>"):
        m = re.search(pat, page, re.S | re.I)
        if m:
            return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(1)))).strip()[:160]
    return ""


def page_date(page):
    m = re.search(r'(?:article:published_time|datePublished)["\']?\s*(?:content=|:)\s*["\']([0-9]{4}-[0-9]{2}-[0-9]{2})', page)
    return m.group(1) if m else None


def scan_page(url):
    try:
        final, page = get(url)
    except Exception as e:
        return {"url": url, "error": str(e)[:120]}
    b = body_of(page)
    hrefs = [h for h in re.findall(r'href\s*=\s*["\']([^"\']+)["\']', b, re.I) if h.startswith("http")]
    # A disclosure in the footer counts, so read the whole page for it.
    text = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>", " ", page, flags=re.S | re.I))
    return {"url": final, "title": page_title(page), "date": page_date(page), "hrefs": hrefs,
            "disclosure": bool(DISCLOSURE.search(text))}


def run_articles(data):
    known = {}
    try:
        for s in json.loads((ROOT / "9nthdimension/articles.json").read_text())["streams"]:
            for i in s.get("published", []):
                if i.get("url"):
                    known.setdefault(s["brand"], {})[i["url"]] = i
    except Exception:
        pass
    sites, articles = [], []
    for brand, roots in SITES.items():
        for site in roots:
            urls = sitemap_urls(site)
            source = "sitemap" if urls else "articles.json"
            host = urllib.parse.urlsplit(site).hostname
            urls = [u for u in urls if (urllib.parse.urlsplit(u).hostname or "").removeprefix("www.") == host.removeprefix("www.")]
            urls += [u for u in known.get(brand, {}) if host in u]
            urls = [u for u in dict.fromkeys(urls) if not SKIP_PATH.search(urllib.parse.urlsplit(u).path)]
            # Section index pages (/guides/ when /guides/x/ exists) list articles; they aren't articles.
            paths = [urllib.parse.urlsplit(u).path.rstrip("/") + "/" for u in urls]
            urls = [u for u, pth in zip(urls, paths) if not any(q != pth and q.startswith(pth) for q in paths)][:MAX_PAGES]
            with ThreadPoolExecutor(8) as ex:
                pages = list(ex.map(scan_page, urls))
            ok = [p for p in pages if "error" not in p]
            # Links on most pages of the site are menu/footer/sidebar links: leave them out.
            freq = {}
            for p in ok:
                for h in set(p["hrefs"]):
                    freq[h] = freq.get(h, 0) + 1
            common = {h for h, n in freq.items() if len(ok) >= 5 and n / len(ok) >= SITEWIDE}
            sitewide_aff = sorted({h for h in common if (classify(h) or {}).get("program")})
            seen_final = set()
            for p in ok:
                if p["url"] in seen_final:
                    continue
                seen_final.add(p["url"])
                links, issues = summarize([h for h in p["hrefs"] if h not in common])
                if links and not p["disclosure"]:
                    issues.append("Has affiliate links but no disclosure line")
                k = known.get(brand, {}).get(p["url"]) or {}
                articles.append({"brand": brand, "url": p["url"], "title": p["title"] or k.get("title") or p["url"],
                                 "date": p["date"] or k.get("date"), "links": links, "issues": issues})
            sites.append({"brand": brand, "site": site, "source": source, "pages": len(ok),
                          "errors": len(pages) - len(ok), "sitewide_affiliate_links": sitewide_aff[:5]})
            print(f"  {brand:22} {site:38} {len(ok):4} pages ({source}), {sum(1 for a in articles if a['brand']==brand and a['links'])} with affiliate links, {len(pages)-len(ok)} errors")
    data["articles"] = sorted(articles, key=lambda a: (a["brand"], a["date"] or "", a["url"]), reverse=True)
    data["sites"] = sites
    data["articles_generated"] = datetime.now(PT).isoformat(timespec="minutes")


# ---------------------------------------------------------------- social (Metricool posts saved by Claude)
def load_metricool(path):
    x = json.loads(Path(path).read_text())
    if isinstance(x, list) and x and isinstance(x[0], dict) and "text" in x[0] and "type" in x[0]:
        x = json.loads(x[0]["text"])       # MCP tool-result wrapper
    return x.get("data", x) if isinstance(x, dict) else x


def run_social(data, pairs):
    posts, by_id = [], {}
    for pair in pairs:
        bid, path = pair.split("=", 1)
        brand = METRICOOL.get(int(bid), bid)
        for p in load_metricool(path):
            if p.get("draft"):
                continue
            by_id[(brand, p["id"])] = (brand, p)
    for brand, p in by_id.values():
        provs = p.get("providers") or []
        text, comment = p.get("text") or "", p.get("firstCommentText") or ""
        pin = (p.get("pinterestData") or {}).get("pinLink")
        urls = URL_RE.findall(text) + URL_RE.findall(comment) + ([pin] if pin else [])
        links, issues = summarize(urls)
        st = {x.get("status") for x in provs}
        status = "failed" if "ERROR" in st or "FAILED" in st else "published" if "PUBLISHED" in st else "scheduled"
        bio = bool(LINK_IN_BIO.search(text + " " + comment))
        if links and not DISCLOSURE.search(text + " " + comment):
            issues.append("Has affiliate links but no #ad / disclosure")
        nets = sorted({NET_NAME.get(x["network"], x["network"].capitalize()) for x in provs}) or ["?"]
        if not links:
            if DISCLOSURE.search(text) and not urls:
                issues.append("Says it's an ad/affiliate post but has no link")
            elif MENTIONS_SHOP.search(text + " " + comment) and (LINKABLE & set(nets) or not bio):
                issues.append("Mentions a product but has no affiliate link")
            if bio and LINKABLE & set(nets):
                issues.append(f"Says \"link in bio\", but {'/'.join(sorted(LINKABLE & set(nets)))} posts can carry the link itself")
        title = ((p.get("pinterestData") or {}).get("pinTitle") or (p.get("tiktokData") or {}).get("title")
                 or (p.get("youtubeData") or {}).get("title") or re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0])[:140]
        posts.append({"brand": brand, "datetime": p["publicationDate"]["dateTime"][:16], "status": status,
                      "networks": nets,
                      "url": next((x.get("publicUrl") for x in provs if x.get("publicUrl")), None),
                      "title": title, "links": links, "issues": sorted(set(issues)), "link_in_bio": bio,
                      "own_site_link": any(urllib.parse.urlsplit(u).hostname and urllib.parse.urlsplit(u).hostname.removeprefix("www.")
                                           in {urllib.parse.urlsplit(r).hostname for r in SITES.get(brand, [])} for u in urls),
                      "has_any_link": bool(urls)})
    old = [s for s in data.get("social", []) if s["brand"] not in {b for b, _ in by_id.values()}]
    data["social"] = sorted(old + posts, key=lambda s: s["datetime"], reverse=True)
    data["social_generated"] = datetime.now(PT).isoformat(timespec="minutes")
    for b in sorted({p["brand"] for p in posts}):
        mine = [p for p in posts if p["brand"] == b]
        print(f"  {b:22} {len(mine):4} posts, {sum(1 for p in mine if p['links'])} with affiliate links")


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("articles", "social"):
        sys.exit(__doc__)
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    data.setdefault("articles", []); data.setdefault("social", [])
    if sys.argv[1] == "articles":
        run_articles(data)
    else:
        run_social(data, sys.argv[2:])
    data["generated"] = datetime.now(PT).isoformat(timespec="minutes")
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {OUT}")
