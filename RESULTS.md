# Results

Every number below was copied from a run on **2026-12-21** (local time; log lines inside the app are in UTC, so they show 2026-12-22). Nothing here is estimated. Where something could not be run, it says so.

## Machine and versions

| | |
|---|---|
| Computer | Laptop, Intel Core i7-11800H (8 cores, 16 threads, 2.30 GHz), 15.8 GB RAM, NVMe SSD |
| System | Windows 11 Home, commands run in Git Bash |
| Python | 3.12.4, SQLite 3.45.3, FastAPI 0.168.4, Uvicorn 0.58.0, httpx 0.29.0, pytest 9.2.0 |
| Node | 24.19.0, npm 11.17.0, React 19.3.1, TypeScript 7.1.2, Vite 8.4.5, Vitest 5.1.2 |

The API server, the benchmark client and the database were all on this one machine.

## 1. Tests

| Command | Result |
|---|---|
| `.venv/Scripts/python -m pytest -q` | **106 passed** in 13.91 s |
| `cd frontend && npm test` | **9 passed** (2 test files) in 3.63 s |
| `cd frontend && npm run build` | type check passed; built `index.html` 0.51 kB, CSS 6.62 kB, JavaScript 236.48 kB (73.52 kB gzipped) |

The backend tests cover cleaning and date parsing, the reason rules, search and every filter against a database of 46 real records, pagination, input validation, watchlist matching, the webhook signature (checked against a published HMAC-SHA256 test value), retry and backoff against a local receiver, sync idempotence, the API cache, logging and metrics. No test uses the network.

## 2. Loading the data

| Command | What happened |
|---|---|
| `rm -rf data out` then `python -m recalls.sync` | **Cold full load: 63.06 s** (wall clock 1 min 3.8 s). 38 API requests, 29,717 records fetched, **29,716 inserted**, 1 skipped (FDA published it without a recall number). |
| `python -m recalls.sync` (second run) | 1.03 s, 1 request for the window from the last stored date to today. 32 records fetched, **0 inserted, 0 updated**, 32 unchanged. Still 29,716 rows. |
| `python -m recalls.sync` (third run, same day) | 0.02 s, **0 requests** (the same window was served from the cache). 0 inserted. |
| `python -m recalls.sync --full --offline` | Whole history re-read from the cache in 10.37 s with **0 requests**: 0 inserted, 29,716 unchanged. |

Checked afterwards with SQL: 29,716 rows, 29,716 distinct recall numbers, 29,716 rows in the full-text index. So repeated runs created **zero duplicate rows**.

- Report dates run from **2012-06-20 to 2026-12-16**. The API said its data was last updated on 2026-12-16 and that it held 29,717 records in total, which matches what was fetched.
- The 29,716 records belong to **8,013 recall events** (one event is one problem at one firm, and can cover many products).
- Size on disk: database 33.9 MB, cached raw API responses 40 MB. Both are in `data/`, which is not committed.

## 3. Smoke path

`python -m recalls.sync --smoke` followed by `python bench.py --smoke`:

- First time: 200 records fetched in 1 request (199 stored, 1 without a recall number skipped) in 1.19 s, then 50 queries with 0 errors. Both commands together took 4.8 s.
- Later runs read the cached response and take about 3.4 s in total.

## 4. Search latency

Command: `python bench.py`. It starts the API on a free local port against the full database (29,716 rows), sends one warm-up request, then sends 1,000 search requests one after another from a single client and times each one end to end (HTTP, query, JSON). The queries are generated from a fixed seed and mix free text, text plus filters, filters only, firm-name search and deep pages. 563 of the 1,000 were distinct; 100 returned no results.

**Final run: 0 errors, 1,000 requests in 20.72 s (48.3 requests per second, one client).**

| Kind of query | Count | p50 | p95 | p99 | Slowest |
|---|---|---|---|---|---|
| **All** | **1,000** | **16.13 ms** | **48.53 ms** | **60.37 ms** | **67.75 ms** |
| Text only | 407 | 12.99 ms | 38.85 ms | 45.80 ms | 50.48 ms |
| Text + filters | 268 | 10.12 ms | 34.05 ms | 48.06 ms | 53.49 ms |
| Filters only | 193 | 24.60 ms | 59.37 ms | 67.30 ms | 67.75 ms |
| Firm name | 86 | 34.77 ms | 56.19 ms | 64.21 ms | 64.21 ms |
| Deep page (page 5 to 40) | 46 | 27.08 ms | 50.97 ms | 60.37 ms | 60.37 ms |

The mean was 20.58 ms. The first request or two after the server starts are slower than this (one filter query took 0.65 s cold and about 0.05 s afterwards), which is why the benchmark sends a warm-up request first.

### A slow query the benchmark found

The first benchmark run had a long tail. With the original SQL (a plain `JOIN` between the text index and the recalls table), the same 1,000 queries gave:

| | p50 | p95 | p99 | Slowest |
|---|---|---|---|---|
| Before (plain `JOIN`), all queries | 24.06 ms | 109.82 ms | 384.63 ms | 1,104.97 ms |
| After (`CROSS JOIN`), all queries | 16.13 ms | 48.53 ms | 60.37 ms | 67.75 ms |
| Before, text + filters only | 36.14 ms | 342.58 ms | 832.74 ms | 1,104.97 ms |
| After, text + filters only | 10.12 ms | 34.05 ms | 48.06 ms | 53.49 ms |

`EXPLAIN QUERY PLAN` showed why. For a text search combined with a class or category filter, SQLite started from the filter's index (for example every Class II row) and then asked the text index about each of those rows one at a time. Writing the join as `CROSS JOIN` makes SQLite run the text search first and then look up each hit by id. One query measured on its own (`ice cream` with Class II, counting matches) went from 1,706.3 ms to 5.6 ms. A test now checks the query plan so the slow plan cannot come back unnoticed.

A second fix came from the manual checks in section 7: a sync that sent 28 webhook messages took 11.9 s (that run also made one request to FDA, which takes about a second), because a new HTTP client was created for every message. After changing the code to reuse one client for the whole run, the same sync with the same 28 messages took 0.85 s (the FDA response was cached by then).

## 5. Reason categories: how well the rules agree with a person reading the text

Command: `python scripts/eval_classifier.py`

- The rules were written first, by looking at common wording in the data. Then 100 records were drawn at random from the full database (fixed seed) and each was labelled by reading its reason text, without looking at what the rules said. The rules were **not changed** after that comparison, so this is a fair check and not a score on examples the rules were tuned to.
- **Category agreement: 95 of 100 (95%).** With only 100 records the true figure could plausibly be anywhere from 88.8% to 97.8% (95% Wilson interval).
- For the 33 records where both said "undeclared allergen", the list of allergens matched exactly in 29 (88%). The four misses were an allergen word that was really part of a product name ("Smoked Salmon", "Dark Chocolate Peanuts", "soy sauce") and one vague mention of "nuts".

| Label | Rules agree |
|---|---|
| Listeria | 25 / 25 |
| Undeclared allergen | 33 / 34 |
| Salmonella | 9 / 9 |
| Temperature, processing or sanitation | 6 / 8 |
| Foreign material | 5 / 5 |
| Other germs | 5 / 5 |
| Undeclared sulfites or color | 4 / 5 |
| Chemical, drug or unapproved ingredient | 4 / 4 |
| E. coli | 2 / 2 |
| Mislabeling | 2 / 2 |
| Other | 0 / 1 |

The five disagreements, for the record: "post-process contamination" (rules said other), a temperature failure that mentions "pathogens" (rules said other germs), a color-labeling error that mentions "plastic bags" (rules said foreign material), "trace amounts of milk" with no word about the label (rules said other), and a consent decree that mentions cGMP (rules said processing).

**Caveats.** The sample is small, and most of it falls in the easy categories (Listeria, Salmonella, plainly worded allergens); the rarer categories have only a handful of examples each. The labels in `tests/fixtures/labelled_sample.json` were drafted with AI assistance during the build, by reading each record. Re-check them by hand (it takes a few minutes) before describing the sample as labelled by a person.

## 6. What the data says

Command: `python scripts/findings.py` (full database, 2012-06-20 to 2026-12-16). FDA lists every recalled product as its own record, so each number is given two ways: by product record (29,716) and by recall event (8,013). An event with products in two categories is counted in both.

**Why food is recalled**

| Reason | Products | Events | Products per event | Class I share of its products |
|---|---|---|---|---|
| Undeclared allergen | 8,299 (27.9%) | 3,110 (38.8%) | 2.7 | 33.6% |
| Listeria | 7,588 (25.5%) | 938 (11.7%) | 8.1 | 81.7% |
| Salmonella | 3,559 (12.0%) | 928 (11.6%) | 3.8 | 85.1% |
| Foreign material | 2,452 (8.3%) | 778 (9.7%) | 3.2 | 0.4% |
| Temperature, processing or sanitation | 2,402 (8.1%) | 419 (5.2%) | 5.7 | 0.8% |
| Other germs (botulism, hepatitis A, ...) | 1,170 (3.9%) | 272 (3.4%) | 4.3 | 17.7% |
| Chemical, drug or unapproved ingredient | 1,102 (3.7%) | 412 (5.1%) | 2.7 | 6.7% |
| Other | 977 (3.3%) | 391 (4.9%) | 2.5 | 16.5% |
| Mislabeling (not an allergen) | 894 (3.0%) | 327 (4.1%) | 2.7 | 9.4% |
| Undeclared sulfites or color | 710 (2.4%) | 380 (4.7%) | 1.9 | 16.3% |
| E. coli | 563 (1.9%) | 125 (1.6%) | 4.5 | 65.5% |

1. **Undeclared allergens are the leading cause of food recalls**, whichever way you count: 27.9% of recalled products and 38.8% of recall events. Most of these are labeling mistakes, not contamination.
2. **Counting products makes Listeria look almost as common as allergens (25.5% against 27.9%), but by event it is less than a third as common (11.7% against 38.8%).** A Listeria event pulls 8.1 products on average, an allergen event 2.7. The largest single event in the data is a Listeria recall of 409 products (reported 2023-03-22).
3. **43.9% of recalled products are Class I**, the class FDA uses when a product could cause serious harm or death (13,057 products; 41.2% of events). Class II is 50.0% and Class III 6.1%. Germs drive Class I: 85.1% of Salmonella products and 81.7% of Listeria products are Class I, against 33.6% for undeclared allergens and 0.4% for foreign material.

**Which allergens are left off the label** (share of the 8,299 allergen products and 3,110 allergen events; a recall can name several)

| Allergen | Products | Events |
|---|---|---|
| Milk | 3,380 (40.7%) | 1,132 (36.4%) |
| Wheat | 1,695 (20.4%) | 622 (20.0%) |
| Soy | 1,667 (20.1%) | 664 (21.4%) |
| Tree nuts | 1,425 (17.2%) | 690 (22.2%) |
| Peanut | 1,391 (16.8%) | 462 (14.9%) |
| Egg | 910 (11.0%) | 415 (13.3%) |
| Fish | 319 (3.8%) | 169 (5.4%) |
| Sesame | 206 (2.5%) | 110 (3.5%) |
| Shellfish | 202 (2.4%) | 94 (3.0%) |

4. **Milk leads by a wide margin**: it is named in 40.7% of allergen products, about twice the next allergen (wheat, 20.4%).

**How the mix has changed** (share of each year's recall events; years follow the FDA report date, 2012 starts on June 20 and 2026 ends on December 16)

| Year | Events | Allergen | Listeria | Salmonella | Foreign material | Class I | Sesame events |
|---|---|---|---|---|---|---|---|
| 2012 | 439 | 29.4% | 12.1% | 21.6% | 7.1% | 50.8% | 1 |
| 2013 | 548 | 33.6% | 9.1% | 11.3% | 8.4% | 41.6% | 2 |
| 2014 | 567 | 38.6% | 8.6% | 13.2% | 5.1% | 43.6% | 2 |
| 2015 | 583 | 47.9% | 13.0% | 12.3% | 6.9% | 52.0% | 0 |
| 2016 | 782 | 37.0% | 17.9% | 10.4% | 9.2% | 48.6% | 1 |
| 2017 | 699 | 44.1% | 15.2% | 11.3% | 7.7% | 45.1% | 2 |
| 2018 | 578 | 43.1% | 12.3% | 11.6% | 8.3% | 33.6% | 1 |
| 2019 | 502 | 33.3% | 12.7% | 8.6% | 12.7% | 34.9% | 1 |
| 2020 | 420 | 41.4% | 10.7% | 9.8% | 12.1% | 36.4% | 5 |
| 2021 | 448 | 41.1% | 9.6% | 9.8% | 13.6% | 34.8% | 3 |
| 2022 | 438 | 41.3% | 10.5% | 10.7% | 13.0% | 38.8% | 3 |
| 2023 | 480 | 46.0% | 7.3% | 6.5% | 11.0% | 33.8% | 28 |
| 2024 | 461 | 36.4% | 14.5% | 8.5% | 8.9% | 36.7% | 18 |
| 2025 | 575 | 34.1% | 11.1% | 13.4% | 12.7% | 40.5% | 23 |
| 2026 | 493 | 32.9% | 5.9% | 15.2% | 11.8% | 39.8% | 20 |

5. **Sesame recalls jumped in 2023.** From 2012 to 2022 there were never more than 5 undeclared-sesame events in a year. In 2023 there were 28, and 18 to 23 in each year since. Sesame became the ninth major allergen that US food labels must declare on January 1, 2023 (FASTER Act).
6. **Counting events, allergens have been the largest single cause in every year**, between 29.4% and 47.9% of events. Their share peaked in 2015 (47.9%) and 2023 (46.0%) and was 32.9% in 2026. Counting products instead, Listeria was the largest category in 2012, 2013, 2015 and 2024, and temperature, processing or sanitation in 2019, because a few very large events dominate those years.
7. **The Class I share of events fell from about half (50.8% in 2012, 52.0% in 2015) to about a third in 2018 (33.6%)** and has been between 33.8% and 40.5% since.
8. **Foreign material (metal, plastic, glass) became more common**: 5.1% to 9.2% of events in 2012 to 2018, and 11.0% to 13.6% in every later year except 2024 (8.9%).
9. Recalled products per year peaked at 3,203 in 2017 and were lowest in 2021 (1,181). California firms account for the most recalled products (4,141), then Texas (1,978), Illinois (1,892), New York (1,829) and Wisconsin (1,426).

These shares rest on the keyword rules from section 5, so treat small differences between categories with care.

## 7. Checks against the running app (real HTTP requests)

The app was started with `.venv/Scripts/python -m uvicorn recalls.api:app --port 8765` and exercised with `curl`.

| Check | Result |
|---|---|
| `GET /health` | 200, `{"status":"ok","recalls":29716, ...,"last_report_date":"2026-12-16"}` |
| `GET /api/recalls?q=peanut butter&state=IL&classification=Class I&page_size=2` | 200, 17 matches in 9 pages, both rows from Illinois and Class I |
| `GET /api/recalls?category=listeria&date_from=2024-01-01&date_to=2024-12-31&page=3&page_size=10` | 200, 384 matches, page 3 of 39 |
| `GET /api/recalls/H-0273-2027` | 200, full record (Ongoing, Class I, Listeria, Florida) |
| `GET /api/recalls/NOPE` | 404 `{"detail":"No recall with that number"}` |
| `GET /api/recalls?state=Wisconsin` | 422 with a message naming the bad field |
| `GET /api/stats` | 200, totals 29,716 / 8,013, 15 years; 1.0 s the first time after start, 0.012 s when repeated (computed once per sync) |
| `GET /` and the two files it links | 200: the built page (`text/html`), its JavaScript (236 kB) and CSS |
| `GET /metrics` | 200, Prometheus text: `http_requests_total{...}` per route and status, latency histogram buckets, `recalls_rows_ingested 29716`, `recalls_last_sync_timestamp_seconds` |
| Request log | One JSON object per request on stderr (time, request id, method, path, query, status, milliseconds) |
| Watchlist | `POST` keyword / state / firm gave 201 (state `fl` stored as `FL`); duplicate gave 409; `"Florida"` as a state gave 422; `DELETE` gave 204, and 404 the second time |
| Subscriptions | `POST` gave 201 and showed the secret; the list does not show it; a `javascript:` address gave 422 |

**Webhook delivery, end to end.** No new recalls had been published since the full load, so a week of new recalls was simulated by deleting the 32 rows with the newest report date (2026-12-16) from the database and moving the sync position back to 2026-12-09. A local receiver (`scripts/webhook_receiver.py`) was registered as a webhook.

- With the watchlist `keyword: wheat` and `state: FL`, `POST /api/sync` fetched 45 records, inserted the 32 missing ones, and reported 28 matches. The receiver got **28 signed messages and verified the HMAC-SHA256 signature on every one**. The delivery log shows 28 attempts, all with status 200. Running the sync again inserted 0 rows and sent 0 messages.
- With the watchlist `keyword: yakiniku` and a second webhook pointing at a port where nothing listens, the same sync reported 1 match. The log shows 1 successful delivery to the live receiver and **3 failed attempts to the dead one**, at 05:38:12, 05:38:14 and 05:38:17 UTC, each with the connection error recorded.
- A request to the receiver with a wrong signature was refused with 401.
- The demo watchlist, webhooks and delivery rows were removed afterwards.

**The page itself.** The served page was opened in headless Microsoft Edge and screenshots of the search, dashboard and watchlist pages were inspected in dark and light mode at 1280 px, and the search page at 520 px. They showed live data from the API. Clicking through the page in a browser by hand was not done; clicks and typing are covered by the 9 frontend tests, which run in a simulated browser.

## 8. Not run

- **Docker.** `Dockerfile` and `docker-compose.yml` were written but not built or started: Docker is not installed on this machine. `docker-compose.yml` and the CI file were only checked to be valid YAML.
- **The GitHub Actions workflow** (`ci/github-actions.yml`) has not run on GitHub. It runs the same three commands as section 1.
- **Concurrent load.** The benchmark uses one client sending requests one after another. Latency under many simultaneous users was not measured.
- **A sync that really finds new FDA data.** FDA published nothing new during the session, so "new recalls arrive" was shown by the rollback described above and by the automated tests.
