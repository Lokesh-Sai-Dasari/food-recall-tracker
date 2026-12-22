import json

import pytest

from recalls import webhooks

SECRET = "a-test-secret-of-enough-length"
PAYLOAD = {"event": "recall.matched", "recall": {"recall_number": "F-0001-2099"}, "matched": []}


def subscription(conn, url) -> dict:
    cursor = conn.execute("INSERT INTO subscriptions (url, secret, created_at) VALUES (?, ?, 'now')", (url, SECRET))
    return {"id": cursor.lastrowid, "url": url, "secret": SECRET}


def attempts(conn) -> list[tuple]:
    return [tuple(row) for row in conn.execute("SELECT attempt, status_code, ok FROM deliveries ORDER BY id")]


def test_sign_matches_a_known_hmac_sha256_value():
    # Published test vector for HMAC-SHA256 (key "key", this well-known sentence).
    assert webhooks.sign("key", b"The quick brown fox jumps over the lazy dog") == (
        "sha256=f7bc83f430538424b13298e6aa6fb143ef4d59a14946175997479dbc2d1a3cd8")


def test_verify_rejects_a_changed_body_or_wrong_secret():
    signature = webhooks.sign(SECRET, b'{"a": 1}')
    assert webhooks.verify(SECRET, b'{"a": 1}', signature)
    assert not webhooks.verify(SECRET, b'{"a": 2}', signature)
    assert not webhooks.verify("another-secret", b'{"a": 1}', signature)


def test_delivery_is_signed_and_logged(empty_conn, receiver):
    assert webhooks.deliver(empty_conn, subscription(empty_conn, receiver.url), PAYLOAD) is True
    request = receiver.requests[0]
    assert json.loads(request["body"]) == PAYLOAD
    assert webhooks.verify(SECRET, request["body"], request["headers"]["X-Recall-Signature"])
    assert request["headers"]["Content-Type"] == "application/json"
    assert attempts(empty_conn) == [(1, 200, 1)]


def test_retries_with_backoff_until_the_receiver_recovers(empty_conn, receiver):
    receiver.statuses = [500, 503]  # fail twice, then answer 200
    waits = []
    ok = webhooks.deliver(empty_conn, subscription(empty_conn, receiver.url), PAYLOAD, sleep=waits.append)
    assert ok is True
    assert len(receiver.requests) == 3
    assert waits == [0.5, 1.0]  # exponential backoff
    assert attempts(empty_conn) == [(1, 500, 0), (2, 503, 0), (3, 200, 1)]


def test_gives_up_after_the_last_attempt(empty_conn, receiver):
    receiver.statuses = [500] * 10
    waits = []
    ok = webhooks.deliver(empty_conn, subscription(empty_conn, receiver.url), PAYLOAD, attempts=4, sleep=waits.append)
    assert ok is False
    assert len(receiver.requests) == 4 and waits == [0.5, 1.0, 2.0]
    assert [row[2] for row in attempts(empty_conn)] == [0, 0, 0, 0]


def test_a_rejected_message_is_not_sent_again(empty_conn, receiver):
    receiver.statuses = [400]
    assert webhooks.deliver(empty_conn, subscription(empty_conn, receiver.url), PAYLOAD, sleep=lambda s: None) is False
    assert attempts(empty_conn) == [(1, 400, 0)]


def test_unreachable_receiver_is_logged_with_the_error(empty_conn, receiver):
    url = receiver.url
    receiver.server.shutdown()
    receiver.server.server_close()  # nothing listens on that port any more
    ok = webhooks.deliver(empty_conn, subscription(empty_conn, url), PAYLOAD, attempts=2, sleep=lambda s: None)
    assert ok is False
    rows = empty_conn.execute("SELECT status_code, ok, error FROM deliveries").fetchall()
    assert len(rows) == 2 and all(row["status_code"] is None and row["error"] for row in rows)


def test_subscription_api_shows_the_secret_only_once(client):
    created = client.post("/api/subscriptions", json={"url": "http://127.0.0.1:9/hook"})
    assert created.status_code == 201 and len(created.json()["secret"]) == 48
    listed = client.get("/api/subscriptions").json()
    assert len(listed) == 1 and "secret" not in listed[0]
    assert client.post("/api/subscriptions", json={"url": "http://127.0.0.1:9/hook"}).status_code == 409
    assert client.delete(f"/api/subscriptions/{created.json()['id']}").status_code == 204
    assert client.get("/api/subscriptions").json() == []
    assert client.delete("/api/subscriptions/999").status_code == 404


@pytest.mark.parametrize("body", [{"url": "not a url"}, {"url": "ftp://example.org/x"}, {},
                                  {"url": "http://127.0.0.1:9/hook", "secret": "short"}])
def test_subscription_api_rejects_bad_input(client, body):
    assert client.post("/api/subscriptions", json=body).status_code == 422
