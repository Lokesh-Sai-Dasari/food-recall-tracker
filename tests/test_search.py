import json
import logging

import pytest

from recalls import search, sync
from recalls.search import fts_query


def test_fts_query_quotes_every_word():
    assert fts_query("peanut butter") == '"peanut" "butter"'
    # Punctuation and FTS5 operators typed by a user cannot break the query.
    assert fts_query('glass-jar "OR" (x*') == '"glass" "jar" "OR" "x"'
    assert fts_query("  ") is None
    assert fts_query(None) is None


def test_list_newest_first_with_default_page(client):
    body = client.get("/api/recalls").json()
    assert body["total"] == 46 and body["page"] == 1 and body["page_size"] == 25 and body["pages"] == 2
    dates = [item["report_date"] for item in body["items"]]
    assert len(dates) == 25 and dates == sorted(dates, reverse=True)
    assert dates[0] == "2026-12-16"


def test_free_text_search(client, raw_records):
    body = client.get("/api/recalls", params={"q": "yellow"}).json()
    expected = {r["recall_number"] for r in raw_records
                if "yellow" in f"{r['product_description']} {r['reason_for_recall']}".lower()}
    assert {item["recall_number"] for item in body["items"]} == expected
    assert body["total"] == len(expected) >= 4


def test_search_needs_every_word_and_stems_plurals(client):
    numbers = lambda q: {i["recall_number"] for i in client.get("/api/recalls", params={"q": q}).json()["items"]}
    assert numbers("lead cinnamon") == {"F-1260-2024"}
    assert "F-1121-2024" in numbers("lead")           # lead, but not in cinnamon
    assert numbers("doughnut") == numbers("doughnuts") == {"F-0142-2016"}
    assert numbers("zzzznotaword") == set()


def test_search_finds_firm_names_and_survives_odd_input(client):
    assert client.get("/api/recalls", params={"q": "Krispy Kreme"}).json()["total"] == 1
    for q in ['"', "*", "(((", "NOT", "a AND", "peanut -butter", "100%"]:
        assert client.get("/api/recalls", params={"q": q}).status_code == 200


@pytest.mark.parametrize("params, field, value", [
    ({"state": "MN"}, "state", "MN"),
    ({"state": "mn"}, "state", "MN"),  # lower case is accepted
    ({"classification": "Class I"}, "classification", "Class I"),
    ({"status": "Ongoing"}, "status", "Ongoing"),
    ({"category": "listeria"}, "category", "listeria"),
])
def test_exact_filters(client, raw_records, params, field, value):
    body = client.get("/api/recalls", params={**params, "page_size": 100}).json()
    assert body["total"] == len(body["items"]) > 0
    assert all(item[field] == value for item in body["items"])
    if field in ("state", "classification", "status"):  # compare with the raw fixture
        assert body["total"] == sum(1 for r in raw_records if r[field] == value)


def test_firm_filter_is_a_case_insensitive_substring(client):
    body = client.get("/api/recalls", params={"firm": "good herbs"}).json()
    assert body["total"] == 2
    assert all(item["recalling_firm"] == "Good Herbs, Inc." for item in body["items"])
    assert client.get("/api/recalls", params={"firm": "%"}).json()["total"] == 0  # % is not a wildcard


def test_date_range_and_combined_filters(client):
    body = client.get("/api/recalls", params={"date_from": "2024-01-01", "date_to": "2024-12-31"}).json()
    assert body["total"] == 5
    assert all(item["report_date"].startswith("2024") for item in body["items"])
    body = client.get("/api/recalls", params={"q": "lead", "state": "NJ", "date_from": "2024-05-01"}).json()
    assert [item["recall_number"] for item in body["items"]] == ["F-1260-2024"]


def test_pagination_covers_everything_once(client):
    seen = []
    for page in range(1, 6):
        body = client.get("/api/recalls", params={"page": page, "page_size": 10}).json()
        assert body["pages"] == 5
        seen += [item["recall_number"] for item in body["items"]]
    assert len(seen) == 46 and len(set(seen)) == 46
    assert client.get("/api/recalls", params={"page": 6, "page_size": 10}).json()["items"] == []


@pytest.mark.parametrize("params", [
    {"state": "XYZ"}, {"state": "1A"}, {"classification": "Class IV"}, {"status": "Open"},
    {"category": "aliens"}, {"page": 0}, {"page_size": 0}, {"page_size": 101},
    {"date_from": "yesterday"}, {"date_from": "2024-12-31", "date_to": "2024-01-01"},
    {"q": "x" * 201},
])
def test_bad_input_is_rejected(client, params):
    assert client.get("/api/recalls", params=params).status_code == 422


def test_detail(client):
    recall = client.get("/api/recalls/H-0264-2027").json()
    assert recall["recalling_firm"] == "Joonsung Trading, Inc."
    assert recall["allergens"] == ["soy", "wheat"]
    assert recall["category_label"] == "Undeclared allergen"
    assert recall["distribution_pattern"] == "Distributed in OR and WA."
    assert client.get("/api/recalls/F-0000-0000").status_code == 404


def test_stats_add_up(client):
    stats = client.get("/api/stats").json()
    assert stats["total"] == 46
    assert stats["first_report_date"] == "2012-10-10" and stats["last_report_date"] == "2026-12-16"
    for group in ("by_year", "by_class", "by_category"):
        assert sum(row["recalls"] for row in stats[group]) == 46
    assert sum(row["recalls"] for row in stats["category_by_year"]) == 46
    assert {row["category"]: row["recalls"] for row in stats["by_category"]}["listeria"] == 5
    assert {row["allergen"]: row["recalls"] for row in stats["by_allergen"]}["wheat"] == 2
    assert stats["events"] == 46


def test_stats_count_products_and_events_separately(client, conn, raw_records):
    # A second product recalled in the same event: one more record, but not one more event.
    sync.upsert(conn, [{**raw_records[0], "recall_number": "F-9999-2013"}])
    conn.commit()
    stats = client.get("/api/stats").json()
    assert stats["total"] == 47 and stats["events"] == 46
    salmonella = next(row for row in stats["by_category"] if row["category"] == "salmonella")
    assert salmonella["recalls"] == 5 and salmonella["events"] == 4


def test_health_and_metrics(client):
    assert client.get("/health").json()["recalls"] == 46
    client.get("/api/recalls", params={"q": "glass"})
    client.get("/api/recalls/H-0264-2027")
    text = client.get("/metrics").text
    assert 'http_requests_total{method="GET",route="/api/recalls",status="200"}' in text
    assert 'route="/api/recalls/{recall_number}"' in text  # the template, not the raw path
    assert 'http_request_duration_seconds_bucket{le="+Inf"}' in text
    assert "recalls_rows_ingested 46" in text
    assert "recalls_last_sync_timestamp_seconds" in text


def test_every_request_is_logged_as_json(client, caplog):
    logger = logging.getLogger("recalls.access")
    logger.addHandler(caplog.handler)
    try:
        response = client.get("/api/recalls", params={"q": "glass"})
    finally:
        logger.removeHandler(caplog.handler)
    entry = json.loads(caplog.records[-1].getMessage())
    assert entry["method"] == "GET" and entry["path"] == "/api/recalls" and entry["status"] == 200
    assert entry["query"] == "q=glass" and entry["ms"] >= 0
    assert entry["request_id"] == response.headers["X-Request-ID"]


def test_text_search_with_a_filter_starts_from_the_text_index(conn):
    """Guards a slow query plan found by the benchmark: filter index first, text index per row."""
    statements = []
    conn.set_trace_callback(statements.append)
    search.search(conn, q="lead", classification="Class II", category="chemical_contaminant")
    conn.set_trace_callback(None)
    queries = [sql for sql in statements if sql.startswith("SELECT")]  # skip SQLite's internal lines
    assert len(queries) == 2  # the count and the page
    for sql in queries:
        plan = [row["detail"] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
        assert plan[0].startswith("SCAN recalls_fts VIRTUAL TABLE"), plan
