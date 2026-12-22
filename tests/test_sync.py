import json
from datetime import date

import httpx
import pytest

from recalls import db, openfda, sync, webhooks

TODAY = date(2026, 12, 21)


class FakeFDA:
    """Stands in for the API: returns the records whose report_date is inside the window."""

    def __init__(self, records):
        self.records = list(records)
        self.calls = []

    def __call__(self, start, end):
        self.calls.append((start, end))
        return [r for r in self.records if start <= r["report_date"] <= end]


def new_recall(raw_records, **changes) -> dict:
    """A copy of a real record, dated after everything in the fixture."""
    base = next(r for r in raw_records if r["recall_number"] == "F-1260-2024")  # lead in cinnamon
    return {**base, "recall_number": "H-0300-2027", "event_id": "200001", "report_date": "20261218", **changes}


def count(conn, table="recalls") -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_first_run_reads_one_window_per_year():
    windows = sync.plan_windows(None, TODAY)
    assert windows[0] == ("20120101", "20121231")
    assert windows[-1] == ("20260101", "20261221")
    assert len(windows) == 15  # 2012 .. 2026, each small enough for the API's skip limit


def test_later_runs_read_only_from_the_last_stored_date():
    assert sync.plan_windows("2026-12-16", TODAY) == [("20261216", "20261221")]


def test_sync_twice_makes_no_duplicates(empty_conn, raw_records):
    fda = FakeFDA(raw_records)
    first = sync.run_sync(empty_conn, fetch=fda, today=TODAY)
    assert first["inserted"] == 46 and first["rows_total"] == 46
    assert first["last_report_date"] == "2026-12-16"
    assert len(fda.calls) == 15

    second = sync.run_sync(empty_conn, fetch=fda, today=TODAY)
    assert fda.calls[15:] == [("20261216", "20261221")]  # incremental: one small window
    assert second["inserted"] == 0 and second["updated"] == 0 and second["unchanged"] == 2
    assert second["rows_total"] == 46
    assert count(empty_conn, "recalls_fts") == 46  # the search index has no duplicates either

    full = sync.run_sync(empty_conn, fetch=fda, today=TODAY, full=True)
    assert full["inserted"] == 0 and full["unchanged"] == 46 and full["rows_total"] == 46


def test_changed_record_is_updated_in_place_and_reindexed(conn, raw_records):
    changed = [{**r, "status": "Terminated", "product_description": "Renamed teriyaki glaze"}
               if r["recall_number"] == "H-0264-2027" else r for r in raw_records]
    summary = sync.run_sync(conn, fetch=FakeFDA(changed), today=TODAY, full=True)
    assert summary["updated"] == 1 and summary["inserted"] == 0 and summary["rows_total"] == 46
    row = conn.execute("SELECT status FROM recalls WHERE recall_number = 'H-0264-2027'").fetchone()
    assert row["status"] == "Terminated"
    hits = lambda word: count(conn, f"recalls_fts WHERE recalls_fts MATCH '{word}'")
    assert hits("teriyaki") == 1 and hits("yakiniku") == 0  # old words are gone from the index


def test_records_without_a_recall_number_are_skipped(empty_conn, raw_records):
    result = sync.upsert(empty_conn, [{**raw_records[0], "recall_number": ""}, raw_records[1]])
    assert result["skipped"] == 1 and len(result["inserted"]) == 1


def test_new_matching_recall_is_sent_to_subscribers(conn, raw_records, receiver):
    sync.run_sync(conn, fetch=FakeFDA(raw_records), today=TODAY)  # sets the sync position
    conn.execute("INSERT INTO watchlist (kind, value, created_at) VALUES ('keyword', 'cinnamon', 'now')")
    conn.execute("INSERT INTO subscriptions (url, secret, created_at) VALUES (?, 'secret-secret-secret', 'now')",
                 (receiver.url,))
    conn.commit()

    arrivals = [new_recall(raw_records),  # matches "cinnamon"
                new_recall(raw_records, recall_number="H-0301-2027", product_description="Plain rice",
                           reason_for_recall="Possible glass")]  # matches nothing
    summary = sync.run_sync(conn, fetch=FakeFDA(raw_records + arrivals), today=TODAY)
    assert summary["inserted"] == 2 and summary["notified"] == 1

    assert len(receiver.requests) == 1
    request = receiver.requests[0]
    assert webhooks.verify("secret-secret-secret", request["body"], request["headers"]["X-Recall-Signature"])
    payload = json.loads(request["body"])
    assert payload["event"] == "recall.matched"
    assert payload["recall"]["recall_number"] == "H-0300-2027"
    assert payload["recall"]["report_date"] == "2026-12-18"
    assert payload["matched"] == [{"kind": "keyword", "value": "cinnamon"}]

    # Running again sends nothing: the recall is no longer new.
    again = sync.run_sync(conn, fetch=FakeFDA(raw_records + arrivals), today=TODAY)
    assert again["inserted"] == 0 and again["notified"] == 0 and len(receiver.requests) == 1


def test_first_load_and_no_notify_send_nothing(empty_conn, raw_records, receiver):
    empty_conn.execute("INSERT INTO watchlist (kind, value, created_at) VALUES ('keyword', 'cinnamon', 'now')")
    empty_conn.execute("INSERT INTO subscriptions (url, secret, created_at) VALUES (?, 's' , 'now')", (receiver.url,))
    sync.run_sync(empty_conn, fetch=FakeFDA(raw_records), today=TODAY)  # history, not news
    fda = FakeFDA(raw_records + [new_recall(raw_records)])
    summary = sync.run_sync(empty_conn, fetch=fda, today=TODAY, notify=False)
    assert summary["inserted"] == 1 and summary["notified"] == 0
    assert receiver.requests == []


def test_sync_endpoint(client, conn, raw_records, monkeypatch):
    sync.run_sync(conn, fetch=FakeFDA(raw_records), today=TODAY)
    monkeypatch.setattr(openfda, "fetch_window", FakeFDA(raw_records + [new_recall(raw_records)]))
    summary = client.post("/api/sync").json()
    assert summary["inserted"] == 1 and summary["rows_total"] == 47
    health = client.get("/health").json()
    assert health["recalls"] == 47 and health["last_report_date"] == "2026-12-18"


# ---- the API client and its cache (httpx.get is replaced, so no network) -----------------

class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self.payload = payload or {"meta": {"results": {"total": 1}}, "results": [{"recall_number": "X"}]}
        self.text = json.dumps(self.payload)

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


@pytest.fixture
def fake_get(monkeypatch, tmp_path):
    monkeypatch.setenv("RECALLS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(openfda.time, "sleep", lambda seconds: None)
    calls = []

    def install(*responses):
        queue = list(responses)

        def get(url, params, **kwargs):
            calls.append({"url": url, "params": params, "headers": kwargs["headers"]})
            return queue.pop(0)
        monkeypatch.setattr(httpx, "get", get)
        return calls
    return install


def test_second_request_for_the_same_page_comes_from_the_cache(fake_get, tmp_path):
    calls = fake_get(FakeResponse())
    first = openfda.fetch_page("20260101", "20261221")
    second = openfda.fetch_page("20260101", "20261221")
    assert first == second and len(calls) == 1
    assert (tmp_path / "raw" / "20260101_20261221_skip0_limit1000.json").exists()
    assert calls[0]["params"]["search"] == "report_date:[20260101 TO 20261221]"
    assert calls[0]["headers"] == {"User-Agent": "food-recall-tracker/1.0"}  # nothing personal


def test_offline_mode_never_calls_the_network(fake_get):
    calls = fake_get()
    with pytest.raises(RuntimeError, match="offline"):
        openfda.fetch_page("20260101", "20261221", offline=True)
    assert calls == []


def test_404_means_no_results_and_rate_limits_are_retried(fake_get):
    calls = fake_get(FakeResponse(404), FakeResponse(429), FakeResponse(500), FakeResponse())
    assert openfda.fetch_page("20270101", "20270102")["results"] == []
    assert openfda.fetch_page("20260101", "20261221")["results"] == [{"recall_number": "X"}]
    assert len(calls) == 4


def test_fetch_window_follows_pagination(fake_get):
    page = lambda n: FakeResponse(payload={"meta": {"results": {"total": 2500}}, "results": [{"n": n}]})
    calls = fake_get(page(1), page(2), page(3))
    assert openfda.fetch_window("20170101", "20171231") == [{"n": 1}, {"n": 2}, {"n": 3}]
    assert [call["params"]["skip"] for call in calls] == [0, 1000, 2000]


def test_database_file_is_created_with_tables(tmp_path):
    conn = db.connect(tmp_path / "sub" / "new.db")
    assert count(conn) == 0 and db.get_state(conn, "last_report_date") is None
    db.set_state(conn, "k", "1")
    db.set_state(conn, "k", "2")
    assert db.get_state(conn, "k") == "2"
    conn.close()
