"""Small client for the openFDA food enforcement API, with an on-disk cache of raw responses."""
import json
import time
from pathlib import Path

import httpx

from . import config

stats = {"network": 0, "cache": 0}  # how many pages came from the network vs. the cache


def fetch_page(start: str, end: str, skip: int = 0, limit: int = config.PAGE_LIMIT, *,
               offline: bool = False, refresh: bool = False) -> dict:
    """Return one page of recalls whose report_date is in [start, end] (YYYYMMDD strings).

    The raw response is saved under data/raw/. The file name contains the whole request,
    so asking for the same page again reads the file and makes no request.
    """
    cache_file = config.data_dir() / "raw" / f"{start}_{end}_skip{skip}_limit{limit}.json"
    if cache_file.exists() and not refresh:
        stats["cache"] += 1
        return json.loads(cache_file.read_text(encoding="utf-8"))
    if offline:
        raise RuntimeError(f"offline mode and no cached page: {cache_file.name}")

    params = {"search": f"report_date:[{start} TO {end}]", "sort": "report_date:desc",
              "limit": limit, "skip": skip}
    for attempt in range(5):
        response = httpx.get(config.API_URL, params=params, timeout=60,
                             headers={"User-Agent": config.USER_AGENT})
        stats["network"] += 1
        if response.status_code == 404:  # openFDA answers 404 when nothing matches
            return {"meta": {"results": {"total": 0}}, "results": []}
        if response.status_code == 429 or response.status_code >= 500:
            time.sleep(2 ** attempt)  # rate limited or server trouble: wait and retry
            continue
        response.raise_for_status()
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(response.text, encoding="utf-8")
        return response.json()
    raise RuntimeError(f"openFDA kept failing for {start}..{end} skip={skip}")


def fetch_window(start: str, end: str, **options) -> list[dict]:
    """Return every recall reported in [start, end], following pagination."""
    records, skip = [], 0
    while True:
        page = fetch_page(start, end, skip, **options)
        records.extend(page["results"])
        skip += config.PAGE_LIMIT
        if skip >= page["meta"]["results"]["total"]:
            return records
