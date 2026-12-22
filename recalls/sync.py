"""Pull recalls from openFDA into SQLite. Safe to run again and again.

    python -m recalls.sync            # first run: whole history; later runs: only what is new
    python -m recalls.sync --full     # re-read the whole history (served from the cache)
    python -m recalls.sync --smoke    # about 200 recent records into data/smoke.db
"""
import argparse
import json
import sqlite3
import time
from datetime import date, datetime, timezone

from . import config, db, openfda, webhooks
from .normalize import normalize

INSERT_SQL = (
    f"INSERT INTO recalls ({', '.join(db.RECALL_COLUMNS)}) "
    f"VALUES ({', '.join(':' + c for c in db.RECALL_COLUMNS)})"
)
UPDATE_SQL = (
    f"UPDATE recalls SET {', '.join(f'{c} = :{c}' for c in db.RECALL_COLUMNS[1:])} "
    "WHERE recall_number = :recall_number"
)


def plan_windows(last_report_date: str | None, today: date) -> list[tuple[str, str]]:
    """Date ranges to fetch, as (start, end) in YYYYMMDD.

    First run: one window per year, because the API cannot skip past 25,000 results.
    Later runs: a single window from the newest report date already stored up to today.
    That window starts on (not after) the last date, so a day that was only half
    published at the last sync is read again; the upsert makes the overlap harmless.
    """
    end = today.strftime("%Y%m%d")
    if last_report_date:
        return [(last_report_date.replace("-", ""), end)]
    windows = [(f"{year}0101", f"{year}1231") for year in range(config.FIRST_YEAR, today.year)]
    return windows + [(f"{today.year}0101", end)]


def upsert(conn: sqlite3.Connection, raw_records: list[dict]) -> dict:
    """Insert new recalls, update changed ones, leave identical ones alone."""
    result = {"inserted": [], "updated": 0, "unchanged": 0, "skipped": 0}
    for raw in raw_records:
        row = normalize(raw)
        if not row["recall_number"]:
            result["skipped"] += 1
            continue
        existing = conn.execute(
            f"SELECT {', '.join(db.RECALL_COLUMNS)} FROM recalls WHERE recall_number = ?",
            (row["recall_number"],),
        ).fetchone()
        if existing is None:
            conn.execute(INSERT_SQL, row)
            result["inserted"].append(row["recall_number"])
        elif dict(existing) != row:
            conn.execute(UPDATE_SQL, row)
            result["updated"] += 1
        else:
            result["unchanged"] += 1
    return result


def run_sync(conn: sqlite3.Connection, *, fetch=None, today: date | None = None,
             full: bool = False, notify: bool = True) -> dict:
    """Fetch what is new, store it, then notify webhook subscribers about watchlist matches."""
    started = time.perf_counter()
    fetch = fetch or openfda.fetch_window  # tests pass a fake so they need no network
    today = today or date.today()
    rows_before = conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0]
    last = None if full else db.get_state(conn, "last_report_date")

    summary = {"fetched": 0, "inserted": 0, "updated": 0, "unchanged": 0, "skipped": 0}
    new_numbers: list[str] = []
    for start, end in plan_windows(last, today):
        records = fetch(start, end)
        result = upsert(conn, records)
        conn.commit()  # one transaction per window
        summary["fetched"] += len(records)
        new_numbers += result.pop("inserted")
        for key, value in result.items():
            summary[key] += value
    summary["inserted"] = len(new_numbers)

    newest = conn.execute("SELECT MAX(report_date) FROM recalls").fetchone()[0]
    if newest:
        db.set_state(conn, "last_report_date", newest)
    db.set_state(conn, "last_sync_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    conn.commit()

    # The very first load is history, not news, so it does not page anyone.
    summary["notified"] = 0
    if notify and rows_before > 0 and new_numbers:
        summary["notified"] = webhooks.notify_new(conn, new_numbers)

    summary["rows_total"] = conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0]
    summary["last_report_date"] = newest
    summary["seconds"] = round(time.perf_counter() - started, 2)
    return summary


def run_smoke(conn: sqlite3.Connection, limit: int = 200) -> dict:
    """Load only the newest `limit` recalls: one request, a few seconds."""
    started = time.perf_counter()
    end = date.today().strftime("%Y%m%d")
    page = openfda.fetch_page(f"{config.FIRST_YEAR}0101", end, skip=0, limit=limit)
    result = upsert(conn, page["results"])
    conn.commit()
    return {"fetched": len(page["results"]), "inserted": len(result["inserted"]),
            "updated": result["updated"], "unchanged": result["unchanged"], "skipped": result["skipped"],
            "rows_total": conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0],
            "seconds": round(time.perf_counter() - started, 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync FDA food recalls into SQLite.")
    parser.add_argument("--full", action="store_true", help="re-read the whole history")
    parser.add_argument("--smoke", action="store_true", help="about 200 records into data/smoke.db")
    parser.add_argument("--offline", action="store_true", help="use only cached responses")
    parser.add_argument("--refresh", action="store_true", help="ignore cached responses")
    parser.add_argument("--no-notify", action="store_true", help="do not send webhooks")
    args = parser.parse_args()

    def fetch(start: str, end: str) -> list[dict]:
        return openfda.fetch_window(start, end, offline=args.offline, refresh=args.refresh)

    if args.smoke:
        summary = run_smoke(db.connect(config.data_dir() / "smoke.db"))
    else:
        summary = run_sync(db.connect(), fetch=fetch, full=args.full, notify=not args.no_notify)
    summary["requests_made"] = openfda.stats["network"]
    summary["pages_from_cache"] = openfda.stats["cache"]
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
