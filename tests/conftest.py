"""Shared fixtures. Nothing here touches the network: the database is built from a small
file of real recall records, and webhooks go to a throwaway server on localhost."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from recalls import db, sync

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def raw_records() -> list[dict]:
    """46 real openFDA records, exactly as the API returns them."""
    return json.loads((FIXTURES / "recalls_sample.json").read_text(encoding="utf-8"))


@pytest.fixture
def empty_conn(tmp_path, monkeypatch):
    monkeypatch.setenv("RECALLS_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RECALLS_DB", str(tmp_path / "test.db"))
    conn = db.connect()
    yield conn
    conn.close()


@pytest.fixture
def conn(empty_conn, raw_records):
    """A database holding the 46 fixture recalls."""
    sync.upsert(empty_conn, raw_records)
    empty_conn.commit()
    return empty_conn


@pytest.fixture
def client(conn):
    from recalls.api import app
    return TestClient(app)


class Receiver:
    """A local webhook receiver. `statuses` is the list of status codes to answer with,
    one per request; when it runs out, the answer is 200."""

    def __init__(self):
        self.requests: list[dict] = []
        self.statuses: list[int] = []
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                receiver.requests.append({"headers": dict(self.headers), "body": body})
                status = receiver.statuses.pop(0) if receiver.statuses else 200
                self.send_response(status)
                self.end_headers()

            def log_message(self, *args):  # keep test output quiet
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def receiver():
    receiver = Receiver()
    yield receiver
    receiver.server.shutdown()
    receiver.server.server_close()
