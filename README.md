# rogeniecordero.com

Public homepage: https://rogeniecordero.com/

Brand partnerships: https://rogeniecordero.com/brands/

- `index.html` — public homepage. It does not link to the internal dashboard.
- `brands/index.html` — sponsorship page for That Momma Tho. `brands/media-kit.pdf` is the one-page kit.
- `9nthdimension/index.html` — internal dashboard. It reads two data files next to it. The public homepage does not link here. Live URL, for operators: https://rogeniecordero.com/9nthdimension/
- `9nthdimension/articles.json` — built by `_hub/collect_articles.py` from each site's publishing calendar (read-only).
- `9nthdimension/social.json` — follower history and social-post problems from Metricool.

No scheduled refresh. The Refresh button on the page re-reads every public article calendar (live from GitHub) and the GoatCounter visit counts in the browser. Followers, social-post problems and Tibi Mundum's articles (private repo) update when Claude is asked to refresh the dashboard. All older per-brand dashboards were retired on 2026-11-22.
