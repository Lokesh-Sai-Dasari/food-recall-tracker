"""SQLite schema and connection helper."""
import sqlite3
from pathlib import Path

from . import config

# Columns copied from the API record (after normalization), in insert order.
RECALL_COLUMNS = [
    "recall_number", "event_id", "status", "classification", "recalling_firm", "city", "state",
    "country", "product_description", "product_quantity", "reason_for_recall",
    "distribution_pattern", "code_info", "voluntary_mandated", "recall_initiation_date",
    "center_classification_date", "report_date", "termination_date", "category", "allergens",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS recalls (
    id INTEGER PRIMARY KEY,
    recall_number TEXT NOT NULL UNIQUE,
    event_id TEXT, status TEXT, classification TEXT,
    recalling_firm TEXT, city TEXT, state TEXT, country TEXT,
    product_description TEXT, product_quantity TEXT, reason_for_recall TEXT,
    distribution_pattern TEXT, code_info TEXT, voluntary_mandated TEXT,
    recall_initiation_date TEXT, center_classification_date TEXT,
    report_date TEXT, termination_date TEXT,
    category TEXT NOT NULL,            -- plain reason category from classify.py
    allergens TEXT NOT NULL DEFAULT '' -- comma-separated, only for undeclared allergens
);
CREATE INDEX IF NOT EXISTS idx_recalls_report_date ON recalls(report_date);
CREATE INDEX IF NOT EXISTS idx_recalls_state ON recalls(state);
CREATE INDEX IF NOT EXISTS idx_recalls_class ON recalls(classification);
CREATE INDEX IF NOT EXISTS idx_recalls_category ON recalls(category);

-- Full-text index over the text people search. It stores no text of its own
-- (content='recalls'); the triggers below keep it in step with the recalls table.
CREATE VIRTUAL TABLE IF NOT EXISTS recalls_fts USING fts5(
    product_description, reason_for_recall, recalling_firm, code_info,
    content='recalls', content_rowid='id',
    tokenize='porter unicode61'  -- stemming: "peanut" also finds "peanuts"
);
CREATE TRIGGER IF NOT EXISTS recalls_ai AFTER INSERT ON recalls BEGIN
    INSERT INTO recalls_fts(rowid, product_description, reason_for_recall, recalling_firm, code_info)
    VALUES (new.id, new.product_description, new.reason_for_recall, new.recalling_firm, new.code_info);
END;
CREATE TRIGGER IF NOT EXISTS recalls_ad AFTER DELETE ON recalls BEGIN
    INSERT INTO recalls_fts(recalls_fts, rowid, product_description, reason_for_recall, recalling_firm, code_info)
    VALUES ('delete', old.id, old.product_description, old.reason_for_recall, old.recalling_firm, old.code_info);
END;
CREATE TRIGGER IF NOT EXISTS recalls_au AFTER UPDATE ON recalls BEGIN
    INSERT INTO recalls_fts(recalls_fts, rowid, product_description, reason_for_recall, recalling_firm, code_info)
    VALUES ('delete', old.id, old.product_description, old.reason_for_recall, old.recalling_firm, old.code_info);
    INSERT INTO recalls_fts(rowid, product_description, reason_for_recall, recalling_firm, code_info)
    VALUES (new.id, new.product_description, new.reason_for_recall, new.recalling_firm, new.code_info);
END;

CREATE TABLE IF NOT EXISTS watchlist (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('keyword', 'firm', 'state')),
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (kind, value)
);
CREATE TABLE IF NOT EXISTS subscriptions (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    secret TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS deliveries (  -- one row per delivery attempt
    id INTEGER PRIMARY KEY,
    subscription_id INTEGER NOT NULL,
    recall_number TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    status_code INTEGER,
    ok INTEGER NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sync_state (key TEXT PRIMARY KEY, value TEXT);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open the database. The first time, create the file and the tables."""
    path = Path(path) if path else config.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'sync_state'").fetchone():
        conn.execute("PRAGMA journal_mode=WAL")  # readers keep working while a sync writes
        conn.executescript(SCHEMA)
    return conn


def get_state(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM sync_state WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_state(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO sync_state(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )
