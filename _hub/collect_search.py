#!/usr/bin/env python3
"""Google Search Console: clicks, impressions, CTR, position and top searches per brand site.

Writes 9nthdimension/search.json for the dashboard's "Google Search" section.
Runs in GitHub Actions (workflow "Refresh search", manual only; there is no schedule).
Usage:  pip install google-auth requests && python3 _hub/collect_search.py

Sign-in (first one set wins):
  GSC_OAUTH_JSON            {"client_id", "client_secret", "refresh_token"} for Rogenie's own Google account,
                            from the "9nth Dimension dashboard" OAuth client in Google Cloud project
                            nth-dimension-517121. Used because Search Console won't accept new service
                            accounts ("email not found" bug since April 2026). Sees every site on that account.
  GSC_SERVICE_ACCOUNT_JSON  a service account key (the project's org policy blocks these).
  default credentials       e.g. keyless Workload Identity Federation (pool "github" is set up, but the
                            service account can't be added to Search Console yet).
Options:
  GSC_DAYS          length of the window, default 28. It is compared with the window just before it.
  GSC_HIDE_QUERIES  set to 1 to leave search terms out of search.json (totals and pages still show).
"""
import json, os, sys, urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "9nthdimension/search.json"
DAYS = int(os.environ.get("GSC_DAYS", "28"))
HIDE_Q = os.environ.get("GSC_HIDE_QUERIES", "").strip() in ("1", "true", "yes")
KEY = os.environ.get("GSC_SERVICE_ACCOUNT_JSON", "").strip()
OAUTH = os.environ.get("GSC_OAUTH_JSON", "").strip()
API = "https://searchconsole.googleapis.com/webmasters/v3"
TOP = 10

# Which dashboard brand each site belongs to (matched on the host, "www." ignored).
BRAND_OF = {
    "9nthdimension.com": "9nth Dimension",
    "mynatalnotes.com": "Natal Notes",
    "aetasliveforever.com": "ÆTAS",
    "parvaregina.com": "ÆTAS",
    "tibimundum.com": "Tibi Mundum",
    "computatio.io": "Computatio",
    "bookbytellc.com": "BookByte",
    "puroge.com": "Purogé",
    "pinoymobilemechanic.com": "Pinoy Mobile Mechanic",
    "intelligentiaantiqua.com": "Intelligentia Antiqua",
    "satsplain.com": "Satsplain",
    "rogeniecordero.com": "rojhxoxo",
}


def host_of(site):
    h = site[len("sc-domain:"):] if site.startswith("sc-domain:") else urllib.parse.urlparse(site).hostname or site
    return h.lower().removeprefix("www.")


SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def session():
    """Sign in as Rogenie's own Google account (GSC_OAUTH_JSON: client_id, client_secret, refresh_token),
    else with a service account key, else with keyless default credentials."""
    import google.auth
    from google.oauth2 import service_account
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import AuthorizedSession
    if OAUTH:
        o = json.loads(OAUTH)
        creds = Credentials(None, refresh_token=o["refresh_token"], client_id=o["client_id"],
                            client_secret=o["client_secret"], token_uri="https://oauth2.googleapis.com/token", scopes=SCOPES)
    elif KEY:
        creds = service_account.Credentials.from_service_account_info(json.loads(KEY), scopes=SCOPES)
    else:
        creds, _ = google.auth.default(scopes=SCOPES)
    return AuthorizedSession(creds)


def query(s, site, start, end, dims=None, limit=TOP, **extra):
    body = {"startDate": start.isoformat(), "endDate": end.isoformat(), "rowLimit": limit, "dataState": "final", **extra}
    if dims:
        body["dimensions"] = dims
    r = s.post(f"{API}/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query", json=body, timeout=60)
    r.raise_for_status()
    return r.json().get("rows", [])


def nums(row):
    return {"clicks": int(row.get("clicks", 0)), "impressions": int(row.get("impressions", 0)),
            "ctr": round(row.get("ctr", 0) * 100, 2), "position": round(row.get("position", 0), 1)}


def totals(s, site, start, end):
    rows = query(s, site, start, end, limit=1)
    return nums(rows[0]) if rows else {"clicks": 0, "impressions": 0, "ctr": 0, "position": None}


def collect(s, site, perm, win):
    cur, prev = win["cur"], win["prev"]
    out = {"site": site, "host": host_of(site), "brand": BRAND_OF.get(host_of(site)), "permission": perm,
           "kind": "domain" if site.startswith("sc-domain:") else "url-prefix",
           "totals": totals(s, site, *cur), "prev": totals(s, site, *prev)}
    out["daily"] = [[r["keys"][0], int(r["clicks"]), int(r["impressions"])]
                    for r in query(s, site, *cur, dims=["date"], limit=DAYS + 5)]
    out["pages"] = [{"page": r["keys"][0], **nums(r)} for r in query(s, site, *cur, dims=["page"])]
    if not HIDE_Q:
        rows = query(s, site, *cur, dims=["query"], limit=250)
        out["queries"] = [{"query": r["keys"][0], **nums(r)} for r in rows[:TOP]]
        # "Almost page 1": searches where the site shows up just below the first page.
        near = [r for r in rows if 8 <= r["position"] <= 20 and r["impressions"] >= 10]
        near.sort(key=lambda r: -r["impressions"])
        out["near"] = [{"query": r["keys"][0], **nums(r)} for r in near[:TOP]]
    return out


def main():
    # Search Console's final numbers lag about 3 days, so the window ends 3 days ago.
    end = date.today() - timedelta(days=3)
    cur = (end - timedelta(days=DAYS - 1), end)
    prev = (cur[0] - timedelta(days=DAYS), cur[0] - timedelta(days=1))
    win = {"cur": cur, "prev": prev}
    doc = {"generated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "days": DAYS,
           "start": cur[0].isoformat(), "end": cur[1].isoformat(),
           "prev_start": prev[0].isoformat(), "prev_end": prev[1].isoformat(),
           "queries_hidden": HIDE_Q, "status": "on", "errors": [], "sites": []}
    if not OAUTH and not KEY and not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
        doc["status"] = "off: add the GSC_OAUTH_JSON secret"
    else:
        try:
            s = session()
            r = s.get(f"{API}/sites", timeout=60)
            r.raise_for_status()
            sites = [x for x in r.json().get("siteEntry", []) if x.get("permissionLevel") != "siteUnverifiedUser"]
        except Exception as e:
            doc["status"] = f"error: {e}"
            sites = []
        # When a host has both a domain property and a URL-prefix one, keep the domain one (it covers both).
        has_domain = {host_of(x["siteUrl"]) for x in sites if x["siteUrl"].startswith("sc-domain:")}
        sites = [x for x in sites if x["siteUrl"].startswith("sc-domain:") or host_of(x["siteUrl"]) not in has_domain]
        for x in sorted(sites, key=lambda x: host_of(x["siteUrl"])):
            try:
                doc["sites"].append(collect(s, x["siteUrl"], x["permissionLevel"], win))
                print(f'{x["siteUrl"]}: ok', file=sys.stderr)
            except Exception as e:  # one site failing must not stop the rest
                doc["errors"].append(f'{x["siteUrl"]}: {e}')
                print("ERROR", x["siteUrl"], e, file=sys.stderr)
        if not sites and doc["status"] == "on":
            doc["status"] = "no sites yet: add the service account's email as a user on each site in Search Console"
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    print(doc["status"], file=sys.stderr)


if __name__ == "__main__":
    main()
