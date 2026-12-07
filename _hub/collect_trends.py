#!/usr/bin/env python3
"""Viral trend tracker: finds outlier posts in each brand's niche and writes 9nthdimension/trends.json.

Runs in GitHub Actions (workflow "Refresh trends", manual only; there is no schedule).
Usage:  python3 _hub/collect_trends.py

Sources, each skipped when its secret is missing:
  YOUTUBE_API_KEY  YouTube Data API v3 (free, 10,000 units a day; one run uses about 3,700).
  APIFY_TOKEN      TikTok (clockworks/tiktok-scraper) and Instagram Reels (apify/instagram-hashtag-scraper).
                   Paid per result. APIFY_MAX_USD caps each actor run (default 1.00).

An "outlier" is a post doing far better than its creator usually does:
  YouTube:   views / the channel's average views per video
  TikTok:    plays / the creator's follower count
  Instagram: plays / the median plays of the other reels found for that brand
"""
import json, os, re, statistics, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "_hub/trend_niches.json").read_text())["brands"]
OUT = ROOT / "9nthdimension/trends.json"
NOW = datetime.now(timezone.utc)
DAYS = int(os.environ.get("TREND_DAYS", "14"))
TOP = int(os.environ.get("TREND_TOP", "8"))
YT_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
APIFY = os.environ.get("APIFY_TOKEN", "").strip()
APIFY_MAX = os.environ.get("APIFY_MAX_USD", "1.00")
PER_TAG = int(os.environ.get("APIFY_PER_HASHTAG", "15"))
MIN_VIEWS = int(os.environ.get("TREND_MIN_VIEWS", "10000"))
MIN_SCORE = float(os.environ.get("TREND_MIN_SCORE", "3"))  # at least 3x the creator's usual


def get(url, data=None, timeout=60):
    req = urllib.request.Request(url, data=json.dumps(data).encode() if data is not None else None,
                                 headers={"Content-Type": "application/json", "User-Agent": "trend-tracker"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def hook_of(text):
    t = re.sub(r"\s+", " ", (text or "")).strip()
    t = re.sub(r"(#\w+\s*)+$", "", t).strip()
    first = re.split(r"(?<=[.!?])\s|\n", t)[0]
    first = first or "(no caption, watch the video)"
    return (first[:117] + "…") if len(first) > 120 else first


def english(sn):
    """Keep English posts: trust YouTube's language tag when set, else reject mostly non-Latin titles."""
    lang = (sn.get("defaultAudioLanguage") or sn.get("defaultLanguage") or "").lower()
    if lang and not lang.startswith("en"):
        return False
    letters = [c for c in sn.get("title", "") if c.isalpha()]
    return not letters or sum(c.isascii() for c in letters) / len(letters) > 0.8


def iso_dur(s):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    return sum(int(v or 0) * k for v, k in zip(m.groups(), (3600, 60, 1))) if m else None


def age_days(dt):
    return max((NOW - dt).total_seconds() / 86400, 0.1)


def short_num(n):
    return f"{n/1e6:.1f}M" if n >= 1e6 else f"{n/1e3:.0f}K" if n >= 1e3 else str(int(n))


def finish(p, brand, niche):
    days = age_days(p["published_dt"])
    p["published"] = p.pop("published_dt").isoformat(timespec="minutes")
    p["format"] = f'{p["platform_label"]}' + (f', {p["duration"]}s' if p.get("duration") else "")
    p["why"] = (f'{p["score"]:.0f}× {p["baseline_label"]} · {short_num(p["views"])} views in '
                f'{"under a day" if days < 1 else f"{days:.0f} days"}')
    snd = p.get("sound")
    trend_sound = snd and not snd["original"]
    p["film"] = (f'{p["duration"] or 15}s vertical clip on the same idea for {brand}'
                 + (", no voiceover: film silent and add the sound in the app" if trend_sound else
                    ", with your own voice or on-screen text"))
    p["onscreen"] = p["hook"]
    p["brief"] = p["film"]
    return p


def slug(t):
    return re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-") or "sound"


def tiktok_sound(it):
    m = it.get("musicMeta") or {}
    name, mid = m.get("musicName"), m.get("musicId")
    if not name:
        return None
    return {"name": name, "artist": m.get("musicAuthor"), "original": bool(m.get("musicOriginal")),
            "url": f"https://www.tiktok.com/music/{slug(name)}-{mid}" if mid else None}


def ig_sound(it):
    m = it.get("musicInfo") or {}
    name, aid = m.get("song_name"), m.get("audio_id")
    if not name:
        return None
    return {"name": name, "artist": m.get("artist_name"), "original": bool(m.get("uses_original_audio")),
            "url": f"https://www.instagram.com/reels/audio/{aid}/" if aid else None}


# ---------------- YouTube ----------------
def youtube(brand, cfg):
    after = (NOW - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q in cfg["youtube"]:
        u = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode({
            "part": "id", "type": "video", "videoDuration": "short", "order": "viewCount", "maxResults": 25,
            "publishedAfter": after, "q": q, "regionCode": "US", "relevanceLanguage": "en", "key": YT_KEY})
        ids += [i["id"]["videoId"] for i in get(u).get("items", [])]
    ids = list(dict.fromkeys(ids))
    vids = []
    for i in range(0, len(ids), 50):
        u = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode({
            "part": "snippet,statistics,contentDetails", "id": ",".join(ids[i:i + 50]), "key": YT_KEY})
        vids += get(u).get("items", [])
    chans = {}
    cids = list({v["snippet"]["channelId"] for v in vids})
    for i in range(0, len(cids), 50):
        u = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode({
            "part": "statistics", "id": ",".join(cids[i:i + 50]), "key": YT_KEY})
        for c in get(u).get("items", []):
            s = c["statistics"]
            n = int(s.get("videoCount") or 0)
            chans[c["id"]] = (int(s.get("viewCount") or 0) / n) if n else None
    out = []
    for v in vids:
        sn, st = v["snippet"], v["statistics"]
        views = int(st.get("viewCount") or 0)
        dur = iso_dur(v["contentDetails"].get("duration"))
        base = chans.get(sn["channelId"])
        if views < MIN_VIEWS or not base or (dur and dur > 180) or not english(sn):
            continue
        out.append({"platform": "YouTube", "platform_label": "YouTube Short",
                    "url": f'https://www.youtube.com/shorts/{v["id"]}', "title": sn["title"], "hook": hook_of(sn["title"]),
                    "creator": sn["channelTitle"], "creator_id": sn["channelId"],
                    "thumb": (sn.get("thumbnails", {}).get("medium") or {}).get("url"),
                    "views": views, "likes": int(st.get("likeCount") or 0), "duration": dur,
                    "baseline": round(base), "baseline_label": "this channel's usual views",
                    "score": round(views / max(base, 1), 1),
                    "published_dt": datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))})
    return out


# ---------------- Apify (TikTok, Instagram) ----------------
def apify(actor, payload):
    u = (f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items?"
         + urllib.parse.urlencode({"token": APIFY, "timeout": 240, "maxTotalChargeUsd": APIFY_MAX}))
    return get(u, payload, timeout=300)


def tiktok(brand, cfg):
    items = apify("clockworks~tiktok-scraper", {"hashtags": cfg["hashtags"], "resultsPerPage": PER_TAG,
                  "shouldDownloadVideos": False, "shouldDownloadCovers": False, "shouldDownloadSubtitles": False,
                  "shouldDownloadSlideshowImages": False, "shouldDownloadAvatars": False})
    out = []
    for it in items:
        plays, fans = it.get("playCount") or 0, (it.get("authorMeta") or {}).get("fans") or 0
        ts = it.get("createTime")
        if not ts or plays < MIN_VIEWS:
            continue
        dt = datetime.fromtimestamp(int(ts), timezone.utc)
        if age_days(dt) > DAYS * 2:
            continue
        out.append({"platform": "TikTok", "platform_label": "TikTok", "url": it.get("webVideoUrl"),
                    "title": hook_of(it.get("text")), "hook": hook_of(it.get("text")),
                    "creator": "@" + ((it.get("authorMeta") or {}).get("name") or "?"),
                    "thumb": (it.get("videoMeta") or {}).get("coverUrl"), "views": plays,
                    "likes": it.get("diggCount") or 0, "duration": (it.get("videoMeta") or {}).get("duration"),
                    "baseline": fans, "baseline_label": "the creator's follower count",
                    "score": round(plays / max(fans, 100), 1), "published_dt": dt, "sound": tiktok_sound(it)})
    return out


def instagram(brand, cfg):
    items = apify("apify~instagram-hashtag-scraper", {"hashtags": cfg["hashtags"], "resultsType": "reels",
                  "resultsLimit": PER_TAG})
    rows = []
    for it in items:
        plays = it.get("videoPlayCount") or it.get("videoViewCount") or it.get("playCount") or 0
        ts = it.get("timestamp")
        if not ts or not plays:
            continue
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if age_days(dt) > DAYS * 2:
            continue
        rows.append((plays, dt, it))
    if not rows:
        return []
    med = statistics.median(r[0] for r in rows) or 1
    out = []
    for plays, dt, it in rows:
        if plays < MIN_VIEWS:
            continue
        cap = it.get("caption") or ""
        out.append({"platform": "Instagram", "platform_label": "Instagram Reel",
                    "url": it.get("url") or f'https://www.instagram.com/reel/{it.get("shortCode")}/',
                    "title": hook_of(cap), "hook": hook_of(cap), "creator": "@" + (it.get("ownerUsername") or "?"),
                    "thumb": it.get("displayUrl"), "views": plays, "likes": it.get("likesCount") or 0,
                    "duration": round(it["videoDuration"]) if it.get("videoDuration") else None,
                    "baseline": round(med), "baseline_label": "the typical reel in this niche",
                    "score": round(plays / med, 1), "published_dt": dt, "sound": ig_sound(it)})
    return out


def main():
    sources = {"YouTube": "on" if YT_KEY else "off: add the YOUTUBE_API_KEY secret",
               "TikTok": "on" if APIFY else "off: needs the APIFY_TOKEN secret (paid)",
               "Instagram": "on" if APIFY else "off: needs the APIFY_TOKEN secret (paid)"}
    fns = {"YouTube": youtube if YT_KEY else None, "TikTok": tiktok if APIFY else None,
           "Instagram": instagram if APIFY else None}
    errors = []

    def scan(brand, cfg):
        posts = []
        for plat, fn in fns.items():
            if not fn:
                continue
            try:
                found = fn(brand, cfg)
            except Exception as e:  # one source failing must not stop the rest
                errors.append(f"{brand} · {plat}: {e}")
                continue
            seen, keep = set(), []
            for p in sorted(found, key=lambda p: (-p["score"], -p["views"])):
                if p["score"] < MIN_SCORE:
                    continue
                who = p.get("creator_id") or p["creator"]
                if who in seen:
                    continue
                seen.add(who)
                keep.append(p)
            posts += keep[:TOP]
        posts.sort(key=lambda p: (-p["score"], -p["views"]))
        print(f"{brand}: {len(posts)} outliers", file=sys.stderr)
        return {"niche": cfg["niche"], "searches": cfg["youtube"], "hashtags": cfg["hashtags"],
                "posts": [finish(p, brand, cfg["niche"]) for p in posts]}

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as ex:
        futs = {b: ex.submit(scan, b, c) for b, c in CFG.items()}
    brands = {b: f.result() for b, f in futs.items()}
    OUT.write_text(json.dumps({"generated": NOW.isoformat(timespec="minutes"), "window_days": DAYS,
                               "sources": sources, "errors": errors, "brands": brands},
                              ensure_ascii=False, indent=1) + "\n")
    for e in errors:
        print("ERROR", e, file=sys.stderr)


if __name__ == "__main__":
    main()
