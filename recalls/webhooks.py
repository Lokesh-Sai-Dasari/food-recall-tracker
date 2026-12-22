"""Tell subscribers about new recalls that match the watchlist.

Each message is a JSON POST. The header X-Recall-Signature holds an HMAC-SHA256 of the
exact body, keyed with the subscription's secret, so the receiver can check who sent it.
"""
import hashlib
import hmac
import json
import sqlite3
import time
from datetime import datetime, timezone

import httpx

from . import config
from .watchlist import matching_items


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def verify(secret: str, body: bytes, signature: str) -> bool:
    """What a receiver should do: recompute the signature and compare in constant time."""
    return hmac.compare_digest(sign(secret, body), signature)


def deliver(conn: sqlite3.Connection, subscription: dict, payload: dict, *, attempts: int = 3,
            backoff: float = 0.5, sleep=time.sleep, post=httpx.post) -> bool:
    """POST one payload. Retry with exponential backoff; log every attempt in `deliveries`."""
    body = json.dumps(payload, sort_keys=True).encode()
    headers = {"Content-Type": "application/json", "User-Agent": config.USER_AGENT,
               "X-Recall-Signature": sign(subscription["secret"], body)}
    for attempt in range(1, attempts + 1):
        status, error = None, None
        try:
            status = post(subscription["url"], content=body, headers=headers, timeout=10).status_code
        except httpx.HTTPError as exc:
            error = f"{type(exc).__name__}: {exc}"[:200]
        ok = status is not None and 200 <= status < 300
        conn.execute(
            "INSERT INTO deliveries (subscription_id, recall_number, attempt, status_code, ok, error, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (subscription["id"], payload["recall"]["recall_number"], attempt, status, int(ok), error, now()),
        )
        conn.commit()
        if ok:
            return True
        if status is not None and 400 <= status < 500 and status != 429:
            return False  # the receiver rejected the message; sending it again will not help
        if attempt < attempts:
            sleep(backoff * 2 ** (attempt - 1))  # 0.5 s, 1 s, 2 s, ...
    return False


def notify_new(conn: sqlite3.Connection, recall_numbers: list[str], **deliver_options) -> int:
    """Send every new recall that matches the watchlist to every subscriber.

    Returns how many recalls matched.
    """
    items = [dict(row) for row in conn.execute("SELECT kind, value FROM watchlist")]
    subscriptions = [dict(row) for row in conn.execute("SELECT id, url, secret FROM subscriptions")]
    if not items or not subscriptions:
        return 0
    matched_count = 0
    with httpx.Client() as client:  # one client for the whole run: connections are reused
        for number in recall_numbers:
            recall = dict(conn.execute("SELECT * FROM recalls WHERE recall_number = ?", (number,)).fetchone())
            matched = matching_items(items, recall)
            if not matched:
                continue
            matched_count += 1
            recall.pop("id")
            payload = {"event": "recall.matched", "sent_at": now(), "matched": matched, "recall": recall}
            for subscription in subscriptions:
                deliver(conn, subscription, payload, post=client.post, **deliver_options)
    return matched_count
