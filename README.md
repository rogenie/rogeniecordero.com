# rogeniecordero.com

Public homepage: https://rogeniecordero.com/

Brand partnerships: https://rogeniecordero.com/brands/

- `index.html` — public homepage. It does not link to the internal dashboard.
- `brands/index.html` — hub. One card per brand. To add a brand, create `brands/<slug>/index.html` (and a media kit in that folder if it has one) and add a card here.
- `brands/thatmommatho/index.html` — That Momma Tho sponsorship page.
- `brands/media-kit.pdf` — That Momma Tho one-page kit. This URL is already in sent email. Do not move it.
- `brands/tibimundum/index.html` — Tibi Mundum sponsorship page. Kit: `brands/tibimundum/media-kit.pdf`. Logo: `brands/tibimundum/logo.svg` (the mark from tibimundum.com).
- `brands/rojhxoxo/index.html` — rojhxoxo sponsorship page. Kit: `brands/rojhxoxo/media-kit.pdf`. Portrait: `brands/rojhxoxo/rogenie.jpg`.
- `christmas2026/index.html` — family Secret Santa 2026. Organizer enters names, gets a private link per person; each link reveals that person's draw. Not linked from the homepage.
- `9nthdimension/index.html` — internal dashboard. It reads two data files next to it. The public homepage does not link here. Live URL, for operators: https://rogeniecordero.com/9nthdimension/
- `9nthdimension/articles.json` — built by `_hub/collect_articles.py` from each site's publishing calendar (read-only).
- `9nthdimension/social.json` — follower history and social-post problems from Metricool.

No scheduled refresh. The Refresh button on the page re-reads every public article calendar (live from GitHub) and the GoatCounter visit counts in the browser. Followers, social-post problems and Tibi Mundum's articles (private repo) update when Claude is asked to refresh the dashboard. All older per-brand dashboards were retired on 2026-11-22.

## Trending (viral trend tracker)

- `9nthdimension/trends.json` — outlier posts per brand niche, shown in each brand's "Trending in this niche" section. Built by `_hub/collect_trends.py` from the searches and hashtags in `_hub/trend_niches.json`.
- Runs only by hand in GitHub Actions: workflow "Refresh trends" (`.github/workflows/trends.yml`), no schedule. The dashboard links to it.
- Secrets: `YOUTUBE_API_KEY` (free YouTube Data API key) turns on YouTube Shorts. `APIFY_TOKEN` turns on TikTok and Instagram Reels, which are paid per result; the optional repo variable `APIFY_MAX_USD` caps each scraper run (default $1.00). Do not add `APIFY_TOKEN` without Rogenie's OK on the spend.

## Google Search (Search Console)

- `9nthdimension/search.json` — clicks, impressions, click rate, average position, top searches, top pages and "almost page 1" searches per site, shown in each brand's "Google Search" section. Built by `_hub/collect_search.py`.
- Runs only by hand in GitHub Actions: workflow "Refresh search" (`.github/workflows/search.yml`), no schedule. Free (Google's Search Console API).
- Sign-in: secret `GSC_OAUTH_JSON` (`client_id`, `client_secret`, `refresh_token`) signs in as Rogenie's own Google account through the "9nth Dimension dashboard" OAuth client in Google Cloud project `nth-dimension-517121`, so every site on that account is picked up. A service account would be cleaner, but Search Console has rejected new service accounts with "email not found" since April 2026, and the project's org policy blocks key files. Keyless Workload Identity Federation (pool `github`) is set up for when that bug is fixed. Sites are matched to brands by host in `BRAND_OF` in the script.
- Search terms are public in `search.json` (Rogenie OK'd this 2026-12-08). Set the repo variable `GSC_HIDE_QUERIES=1` to hide them.

## Affiliate links

- `9nthdimension/affiliates.json` — which articles and social posts carry an affiliate link (Amazon tag, amzn.to, ShareASale, Awin, CJ, Impact, LTK, ShopMy, Booking.com and other travel programs, and more) and which don't, shown in each brand's "Affiliate links" section. Built by `_hub/collect_affiliates.py`. Free.
- Articles: workflow "Refresh affiliate links" (`.github/workflows/affiliates.yml`), manual only, no schedule. It reads each site's sitemap, opens every article page and lists the affiliate links inside the article. Links that sit on most pages of a site (menus, footers) are ignored. Sites are listed in `SITES` in the script. Articles published after the last scan show as "Not checked yet".
- Social posts: Metricool's API needs a paid plan, so Claude refreshes this half through the Metricool connector: `getScheduledPosts` per brand (it returns published posts too), saved to JSON, then `python3 _hub/collect_affiliates.py social BRAND_ID=file.json ...`. Brands not in the run keep their earlier posts. It checks the caption, first comment and Pinterest link, and flags untagged Amazon links, affiliate links with no #ad disclosure, product mentions with no link, and "link in bio" on Facebook/YouTube/Pinterest, where the post itself can carry the link.
