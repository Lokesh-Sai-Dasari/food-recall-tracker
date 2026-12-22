"""The web API. Run with:  uvicorn recalls.api:app

Everything lives under /api, plus /health and /metrics. If frontend/dist exists
(after `npm run build`), the same process also serves the web page at /.
"""
import json
import logging
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl, field_validator

from . import config, db, search, sync, watchlist, webhooks
from .classify import CATEGORY_LABELS
from .metrics import Metrics

app = FastAPI(title="Food Recall Tracker", version="1.0.0")
metrics = Metrics()
access_log = logging.getLogger("recalls.access")  # one JSON object per line, on stderr
if not access_log.handlers:
    access_log.addHandler(logging.StreamHandler())
    access_log.setLevel(logging.INFO)
    access_log.propagate = False
sync_lock = threading.Lock()

Classification = Literal["Class I", "Class II", "Class III"]
Status = Literal["Ongoing", "Completed", "Terminated"]
Category = Literal[tuple(CATEGORY_LABELS)]  # type: ignore[valid-type]


def get_conn():
    """One short-lived SQLite connection per request."""
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()


@app.middleware("http")
async def log_and_measure(request: Request, call_next):
    """Write one JSON log line per request and feed the /metrics counters."""
    started = time.perf_counter()
    request_id = uuid.uuid4().hex[:12]
    response = await call_next(request)
    seconds = time.perf_counter() - started
    route = request.scope.get("route")
    # Use the route template ("/api/recalls/{recall_number}"), not the raw path, as the label.
    route_name = getattr(route, "path", None) or ("static" if response.status_code < 400 else "unmatched")
    metrics.observe(request.method, route_name, response.status_code, seconds)
    response.headers["X-Request-ID"] = request_id
    access_log.info(json.dumps({
        "time": webhooks.now(), "request_id": request_id, "method": request.method,
        "path": request.url.path, "query": request.url.query, "status": response.status_code,
        "ms": round(seconds * 1000, 2),
    }))
    return response


# ---- recalls ---------------------------------------------------------------------------

@app.get("/api/recalls")
def list_recalls(
    q: str | None = Query(None, max_length=200, description="Free-text search"),
    state: str | None = Query(None, pattern="^[A-Za-z]{2}$", description="Two-letter state of the firm"),
    classification: Classification | None = None,
    status: Status | None = None,
    category: Category | None = None,
    firm: str | None = Query(None, max_length=100, description="Part of the firm name"),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(1, ge=1, le=100_000),
    page_size: int = Query(25, ge=1, le=100),
    conn: sqlite3.Connection = Depends(get_conn),
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must not be after date_to")
    return search.search(
        conn, q=q, state=state.upper() if state else None, classification=classification,
        status=status, category=category, firm=firm,
        date_from=date_from.isoformat() if date_from else None,
        date_to=date_to.isoformat() if date_to else None, page=page, page_size=page_size)


@app.get("/api/recalls/{recall_number}")
def recall_detail(recall_number: str, conn: sqlite3.Connection = Depends(get_conn)):
    recall = search.get_recall(conn, recall_number)
    if recall is None:
        raise HTTPException(404, "No recall with that number")
    return recall


stats_cache: dict = {}


@app.get("/api/stats")
def statistics(conn: sqlite3.Connection = Depends(get_conn)):
    # The numbers change only when a sync adds or updates rows, so compute them once per sync.
    key = (str(config.db_path()), db.get_state(conn, "last_sync_at"),
           conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0])
    if key not in stats_cache:
        stats_cache.clear()
        stats_cache[key] = search.stats(conn)
    return stats_cache[key]


@app.get("/api/categories")
def categories():
    return [{"category": key, "label": label} for key, label in CATEGORY_LABELS.items()]


# ---- watchlist -------------------------------------------------------------------------

class WatchItemIn(BaseModel):
    kind: Literal["keyword", "firm", "state"]
    value: str = Field(min_length=2, max_length=80)

    @field_validator("value")
    @classmethod
    def tidy(cls, value: str, info):
        value = " ".join(value.split())
        if info.data.get("kind") == "state":
            value = value.upper()
            if not (len(value) == 2 and value.isalpha()):
                raise ValueError("a state must be a two-letter code such as WI")
        if len(value) < 2:
            raise ValueError("value is too short")
        return value


@app.get("/api/watchlist")
def list_watchlist(conn: sqlite3.Connection = Depends(get_conn)):
    return [dict(row) for row in conn.execute("SELECT * FROM watchlist ORDER BY id")]


@app.post("/api/watchlist", status_code=201)
def add_watch_item(item: WatchItemIn, conn: sqlite3.Connection = Depends(get_conn)):
    try:
        cursor = conn.execute("INSERT INTO watchlist (kind, value, created_at) VALUES (?, ?, ?)",
                              (item.kind, item.value, webhooks.now()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That item is already on the watchlist")
    conn.commit()
    return dict(conn.execute("SELECT * FROM watchlist WHERE id = ?", (cursor.lastrowid,)).fetchone())


@app.delete("/api/watchlist/{item_id}", status_code=204)
def delete_watch_item(item_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    if conn.execute("DELETE FROM watchlist WHERE id = ?", (item_id,)).rowcount == 0:
        raise HTTPException(404, "No watchlist item with that id")
    conn.commit()


@app.get("/api/watchlist/matches")
def watchlist_matches(limit: int = Query(20, ge=1, le=100), scan: int = Query(1000, ge=1, le=5000),
                      conn: sqlite3.Connection = Depends(get_conn)):
    """The newest recalls that match the watchlist (looks at the latest `scan` recalls)."""
    items = [dict(row) for row in conn.execute("SELECT kind, value FROM watchlist")]
    found = []
    for row in conn.execute("SELECT * FROM recalls ORDER BY report_date DESC, id DESC LIMIT ?", (scan,)):
        matched = watchlist.matching_items(items, dict(row))
        if matched:
            found.append({**search.as_recall(row), "matched": matched})
            if len(found) == limit:
                break
    return found


# ---- webhook subscriptions -------------------------------------------------------------

class SubscriptionIn(BaseModel):
    url: HttpUrl
    secret: str | None = Field(None, min_length=16, max_length=200)


@app.get("/api/subscriptions")
def list_subscriptions(conn: sqlite3.Connection = Depends(get_conn)):
    # The secret is shown only once, when the subscription is created.
    return [dict(row) for row in conn.execute("SELECT id, url, created_at FROM subscriptions ORDER BY id")]


@app.post("/api/subscriptions", status_code=201)
def add_subscription(body: SubscriptionIn, conn: sqlite3.Connection = Depends(get_conn)):
    secret = body.secret or secrets.token_hex(24)
    try:
        cursor = conn.execute("INSERT INTO subscriptions (url, secret, created_at) VALUES (?, ?, ?)",
                              (str(body.url), secret, webhooks.now()))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That URL is already subscribed")
    conn.commit()
    return {"id": cursor.lastrowid, "url": str(body.url), "secret": secret}


@app.delete("/api/subscriptions/{subscription_id}", status_code=204)
def delete_subscription(subscription_id: int, conn: sqlite3.Connection = Depends(get_conn)):
    if conn.execute("DELETE FROM subscriptions WHERE id = ?", (subscription_id,)).rowcount == 0:
        raise HTTPException(404, "No subscription with that id")
    conn.commit()


@app.get("/api/deliveries")
def list_deliveries(limit: int = Query(50, ge=1, le=500), conn: sqlite3.Connection = Depends(get_conn)):
    return [dict(row) for row in conn.execute("SELECT * FROM deliveries ORDER BY id DESC LIMIT ?", (limit,))]


# ---- sync, health, metrics ---------------------------------------------------------------

@app.post("/api/sync")
def trigger_sync(conn: sqlite3.Connection = Depends(get_conn)):
    """Fetch new recalls now and send webhooks. Only one sync runs at a time."""
    if not sync_lock.acquire(blocking=False):
        raise HTTPException(409, "A sync is already running")
    try:
        return sync.run_sync(conn)
    finally:
        sync_lock.release()


@app.get("/health")
def health(conn: sqlite3.Connection = Depends(get_conn)):
    return {"status": "ok", "recalls": conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0],
            "last_sync_at": db.get_state(conn, "last_sync_at"),
            "last_report_date": db.get_state(conn, "last_report_date")}


@app.get("/metrics", response_class=PlainTextResponse)
def prometheus_metrics(conn: sqlite3.Connection = Depends(get_conn)):
    last_sync = db.get_state(conn, "last_sync_at")
    last_sync_ts = int(datetime.fromisoformat(last_sync).timestamp()) if last_sync else 0
    return metrics.render({
        "recalls_rows_ingested": conn.execute("SELECT COUNT(*) FROM recalls").fetchone()[0],
        "recalls_last_sync_timestamp_seconds": last_sync_ts,
    })


# Serve the built web page (must be added last so it does not hide the API routes).
DIST = config.ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
