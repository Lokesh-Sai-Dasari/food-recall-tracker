"""Read queries: search with filters, one recall, and the dashboard statistics."""
import re
import sqlite3
from collections import Counter

from .classify import ALLERGENS, CATEGORY_LABELS

LIST_COLUMNS = ("recall_number, report_date, classification, status, recalling_firm, city, state, "
                "product_description, reason_for_recall, category, allergens")


def fts_query(text: str) -> str | None:
    """Turn what the user typed into a safe FTS5 query: every word must appear.

    Each word is quoted, so characters such as - " * ( ) cannot be read as FTS5 operators.
    """
    words = re.findall(r"[A-Za-z0-9]+", text or "")
    return " ".join(f'"{word}"' for word in words) or None


def as_recall(row: sqlite3.Row) -> dict:
    recall = dict(row)
    recall["allergens"] = [a for a in recall["allergens"].split(",") if a]
    recall["category_label"] = CATEGORY_LABELS[recall["category"]]
    return recall


def search(conn: sqlite3.Connection, *, q: str | None = None, state: str | None = None,
           classification: str | None = None, status: str | None = None, category: str | None = None,
           firm: str | None = None, date_from: str | None = None, date_to: str | None = None,
           page: int = 1, page_size: int = 25) -> dict:
    """Return one page of matching recalls plus the total number of matches."""
    where, params = [], []
    match = fts_query(q)
    if match:
        # CROSS JOIN makes SQLite run the text search first and then look up each hit by id.
        # With a plain JOIN it sometimes started from a filter's index (e.g. all Class II rows)
        # and probed the text index once per row, which took over a second.
        source = "recalls_fts CROSS JOIN recalls r ON r.id = recalls_fts.rowid"
        where.append("recalls_fts MATCH ?")
        params.append(match)
        order = "bm25(recalls_fts), r.report_date DESC"  # best text match first
    else:
        source = "recalls r"
        order = "r.report_date DESC, r.id DESC"  # newest first
    for column, value in (("state", state), ("classification", classification),
                          ("status", status), ("category", category)):
        if value:
            where.append(f"r.{column} = ?")
            params.append(value)
    if firm:
        escaped = firm.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append("r.recalling_firm LIKE ? ESCAPE '\\'")
        params.append(f"%{escaped}%")
    if date_from:
        where.append("r.report_date >= ?")
        params.append(date_from)
    if date_to:
        where.append("r.report_date <= ?")
        params.append(date_to)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    total = conn.execute(f"SELECT COUNT(*) FROM {source} {where_sql}", params).fetchone()[0]
    columns = ", ".join(f"r.{c.strip()}" for c in LIST_COLUMNS.split(","))
    rows = conn.execute(
        f"SELECT {columns} FROM {source} {where_sql} ORDER BY {order} LIMIT ? OFFSET ?",
        [*params, page_size, (page - 1) * page_size],
    ).fetchall()
    return {"total": total, "page": page, "page_size": page_size,
            "pages": (total + page_size - 1) // page_size, "items": [as_recall(row) for row in rows]}


def get_recall(conn: sqlite3.Connection, recall_number: str) -> dict | None:
    row = conn.execute("SELECT * FROM recalls WHERE recall_number = ?", (recall_number,)).fetchone()
    return as_recall(row) if row else None


def stats(conn: sqlite3.Connection) -> dict:
    """Counts for the dashboard.

    FDA lists every recalled product as its own record, and one recall event (one problem at
    one firm) can cover hundreds of products. So categories are counted both ways:
    `recalls` = product records, `events` = distinct recall events.
    """
    total, events, first, last = conn.execute(
        "SELECT COUNT(*), COUNT(DISTINCT event_id), MIN(report_date), MAX(report_date) FROM recalls"
    ).fetchone()
    by_year = [dict(row) for row in conn.execute(
        "SELECT substr(report_date, 1, 4) AS year, COUNT(*) AS recalls, "
        "COUNT(DISTINCT event_id) AS events, "
        "SUM(classification = 'Class I') AS class_i, SUM(classification = 'Class II') AS class_ii, "
        "SUM(classification = 'Class III') AS class_iii "
        "FROM recalls GROUP BY year ORDER BY year")]
    by_class = [dict(row) for row in conn.execute(
        "SELECT classification, COUNT(*) AS recalls, COUNT(DISTINCT event_id) AS events "
        "FROM recalls GROUP BY classification ORDER BY classification")]
    by_state = [dict(row) for row in conn.execute(
        "SELECT state, COUNT(*) AS recalls, COUNT(DISTINCT event_id) AS events FROM recalls "
        "WHERE length(state) = 2 GROUP BY state ORDER BY recalls DESC")]
    by_category = [{**dict(row), "label": CATEGORY_LABELS[row["category"]]} for row in conn.execute(
        "SELECT category, COUNT(*) AS recalls, COUNT(DISTINCT event_id) AS events, "
        "SUM(classification = 'Class I') AS class_i "
        "FROM recalls GROUP BY category ORDER BY recalls DESC")]
    category_by_year = [dict(row) for row in conn.execute(
        "SELECT substr(report_date, 1, 4) AS year, category, COUNT(*) AS recalls, "
        "COUNT(DISTINCT event_id) AS events FROM recalls GROUP BY year, category ORDER BY year")]

    # A recall can name several allergens, so these counts add up to more than the allergen total.
    allergen_recalls, allergen_events = Counter(), {name: set() for name in ALLERGENS}
    for row in conn.execute("SELECT allergens, event_id FROM recalls WHERE category = 'undeclared_allergen'"):
        for name in filter(None, row["allergens"].split(",")):
            allergen_recalls[name] += 1
            allergen_events[name].add(row["event_id"])
    by_allergen = [{"allergen": name, "recalls": count, "events": len(allergen_events[name])}
                   for name, count in allergen_recalls.most_common()]

    return {"total": total, "events": events, "first_report_date": first, "last_report_date": last,
            "by_year": by_year, "by_class": by_class, "by_state": by_state,
            "by_category": by_category, "by_allergen": by_allergen, "category_by_year": category_by_year}
