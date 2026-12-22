# Food Recall Tracker

A restaurant supplier, a grocer or a food bank needs to know quickly when a product it carries is recalled. The US Food and Drug Administration (FDA) publishes every food recall through a free public API, but the raw feed is hard to search and nobody watches it all day. This project pulls every recall into a local database, makes the whole history searchable, shows what is going on in a dashboard, and sends an alert when a new recall matches something on your watchlist.

Built with AI pair-programming (Claude Code); I reviewed and ran it.

## What it does

- **Loads the full history.** 29,716 recalled products from 8,013 recall events, reported between June 2012 and December 2026, are stored in one SQLite file. Later runs fetch only what is new.
- **Search.** Type any words (product, reason or firm) and narrow the results by state, class, status, reason category, firm name and date range. Results are paged, and clicking a product opens everything FDA published about that recall.
- **Dashboard.** Recalls per year, by class, by reason and by state, and which allergens are most often left off the label. A switch lets you count either recalled products or recall events, because one event can cover hundreds of products.
- **Watchlist and alerts.** List the keywords, firms and states you care about. After each sync, every new recall that matches is sent to the web addresses you registered (webhooks). Each message is signed so the receiver can check it is genuine, failed deliveries are retried, and every attempt is logged.
- **Plain reason categories.** FDA describes the reason for a recall in free text. Readable keyword rules sort each recall into one of eleven categories (undeclared allergen and which allergen, Listeria, Salmonella, E. coli, foreign material, and so on).

## Data source

The data is the openFDA food enforcement report feed, `https://api.fda.gov/food/enforcement.json`. It is public and needs no API key. The API returns at most 1,000 records per request and cannot skip past 25,000 results, so the first load asks for one year at a time. Every raw response is saved under `data/raw/`, so loading the data again makes no requests. Requests carry only a generic `User-Agent` and no personal details.

openFDA asks users not to rely on this data for medical decisions. Treat this tool as an early warning and read the official FDA notice before acting.

## How it is built

```
openFDA API ──> recalls/openfda.py ──> recalls/sync.py ──> SQLite (data/recalls.db)
                (fetch + cache)        (clean, classify,     │  recalls table + full-text index
                                        insert or update)    │  watchlist, subscriptions, deliveries
                                             │               │
                                             └─> webhooks.py ┘──> signed POST to subscribers
                                                             │
browser <── React page (frontend/) <── recalls/api.py (FastAPI) reads the same file
```

| File | What it does |
|---|---|
| `recalls/openfda.py` | Fetches pages from the API, retries on rate limits, caches raw responses on disk. |
| `recalls/normalize.py` | Cleans one raw record: tidy whitespace, real dates, consistent class and state values. |
| `recalls/classify.py` | The keyword rules that turn a free-text reason into a category and a list of allergens. |
| `recalls/sync.py` | Plans which date ranges to fetch, inserts new recalls, updates changed ones, never duplicates. |
| `recalls/db.py` | The SQLite tables and the full-text search index (FTS5) with the triggers that keep it current. |
| `recalls/search.py` | The search query builder, the detail lookup and the dashboard statistics. |
| `recalls/watchlist.py` | Decides whether a recall matches a keyword, a firm or a state. |
| `recalls/webhooks.py` | Signs each alert with HMAC-SHA256, sends it, retries with backoff, logs every attempt. |
| `recalls/metrics.py` | Request counters and a latency histogram in the Prometheus text format. |
| `recalls/api.py` | The FastAPI app: routes, input checks, request logging, and serving the built web page. |
| `frontend/src/` | The React + TypeScript page: search, dashboard and watchlist. Charts are plain SVG and CSS. |
| `bench.py` | Fires 1,000 varied search requests at the API and reports latency percentiles. |
| `scripts/` | `eval_classifier.py` (rule agreement), `findings.py` (data findings), `webhook_receiver.py` (try alerts locally). |

### API

| Method and path | Purpose |
|---|---|
| `GET /api/recalls` | Search. Parameters: `q`, `state`, `classification`, `status`, `category`, `firm`, `date_from`, `date_to`, `page`, `page_size` (1 to 100). Bad values get a 422 answer that says what is wrong. |
| `GET /api/recalls/{recall_number}` | Everything about one recall. |
| `GET /api/stats` | Dashboard numbers: by year, class, state, reason category and allergen. |
| `GET/POST /api/watchlist`, `DELETE /api/watchlist/{id}` | Manage the watchlist. `GET /api/watchlist/matches` lists recent recalls that match it. |
| `GET/POST /api/subscriptions`, `DELETE /api/subscriptions/{id}` | Manage webhooks. The signing secret is shown once, when the webhook is created. |
| `GET /api/deliveries` | The webhook delivery log. |
| `POST /api/sync` | Fetch new recalls now and send alerts. |
| `GET /health`, `GET /metrics` | Health check, and Prometheus metrics (request counts, latency histogram, rows ingested, last sync time). |

FastAPI also serves interactive API documentation at `/docs`.

### Webhook messages

Each alert is a JSON `POST` with the recall and the watchlist items it matched. The header `X-Recall-Signature` is `sha256=` followed by the HMAC-SHA256 of the exact request body, keyed with the webhook's secret. A receiver recomputes it and compares (see `recalls.webhooks.verify`). A delivery is tried up to three times, waiting 0.5 s and then 1 s between tries. A 4xx answer (other than 429) is not retried, because sending the same message again would not help.

## How to run it

You need Python 3.12 and Node 24. Commands are shown for Git Bash on Windows; on macOS or Linux use `.venv/bin/python` instead of `.venv/Scripts/python`.

```bash
# 1. Backend: install, test, load the data
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m recalls.sync            # first run loads the whole history (about a minute)

# 2. Frontend: install, test, build
cd frontend
npm ci
npm test
npm run build
cd ..

# 3. Start everything from one process, then open http://127.0.0.1:8000
.venv/Scripts/python -m uvicorn recalls.api:app --port 8000
```

Run `python -m recalls.sync` again whenever you want fresh data (for example from a daily scheduled task); it only fetches what is new and then sends the alerts. Other options: `--full` re-reads the whole history, `--offline` uses only cached responses, `--refresh` ignores the cache, `--no-notify` skips the alerts.

**Quick check in a few seconds.** `python -m recalls.sync --smoke` loads only the 200 newest records into `data/smoke.db`, and `python bench.py --smoke` starts a server on that file and runs 50 queries.

**Frontend development.** Run the API on port 8000, then `npm run dev` inside `frontend/`. The dev server forwards `/api` calls to the API.

**Trying the alerts on your own machine.** Start `python scripts/webhook_receiver.py --secret some-long-secret-value`, then register `http://127.0.0.1:9000/hook` with the same secret (`POST /api/subscriptions` with `{"url": ..., "secret": ...}`), add a watchlist item, and run a sync when new recalls are out.

**Docker.** `docker compose up --build` builds the page and runs the app on port 8000; `docker compose run --rm sync` loads or refreshes the data. These files were written with care but have not been run on the development machine, which has no Docker.

**Continuous integration.** A GitHub Actions workflow is in `ci/github-actions.yml`. Copy it to `.github/workflows/` to enable it.

## Results in short

All numbers are from real runs on 2026-12-21; the exact commands and full output are in [RESULTS.md](RESULTS.md).

- **Data:** 29,716 recalled products in 8,013 recall events, reported from 2012-06-20 to 2026-12-16. The full first load took 63 seconds (38 requests). Running the sync again added zero rows.
- **Search speed:** over 1,000 search requests against the full database, half finished in about 16 ms and 95% within 49 ms.
- **A bottleneck found and fixed:** the first benchmark showed some searches taking over a second. SQLite was starting from a filter's index and checking the text index once per row. Forcing the text search to run first brought the slowest request from 1,105 ms down to 68 ms.
- **Tests:** 106 backend tests and 9 frontend tests pass. None of them needs the network.
- **Reason categories:** the keyword rules agree with 95 of 100 real records that were labelled by reading them one at a time (the labels were drafted with AI assistance; see the caveat in `RESULTS.md`).
- **What the data says:** undeclared allergens are the most common reason for a food recall: 28% of recalled products and 39% of recall events. Milk is the allergen most often left off the label (41% of allergen recalls). Listeria causes only 12% of events but 26% of recalled products, because one contaminated ingredient pulls many products off the shelf. 44% of recalled products are Class I, the most dangerous class. Recalls for undeclared sesame jumped from at most 5 events a year to 28 in 2023, the year sesame became a major allergen under US law.

## Limits

- The reason categories and allergens come from keyword rules, so a few recalls are filed wrongly. An allergen that only appears in a product name inside the reason text can be picked up by mistake.
- A normal sync looks only at report dates from the last stored date onward. If FDA later edits an old record (for example, changes its status to Terminated), run `python -m recalls.sync --full --refresh` to pick that up.
- A record that FDA publishes without a recall number is skipped (one record on the day of the full load).
- A state on the watchlist matches the recalling firm's state and states named in the free-text distribution field; that text is messy, so matching is best effort.
- There is no login. Anyone who can reach the server can edit the watchlist and register webhook addresses, so run it on your own machine or a trusted network.
- SQLite and a single server process are plenty for one organization; many users writing at once would need a different database.

## License

MIT, see [LICENSE](LICENSE).
