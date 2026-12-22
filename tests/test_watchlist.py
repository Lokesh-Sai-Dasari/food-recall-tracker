import pytest

from recalls.watchlist import distributed_in, matches, matching_items

RECALL = {
    "recalling_firm": "Joonsung Trading, Inc.", "state": "OR",
    "product_description": "Yakiniku Marinade Sauce packaged in 1-gal jugs. Contains Milk and Tuna.",
    "reason_for_recall": "Undeclared Wheat. Contains statement does not declare soy.",
    "distribution_pattern": "Distributed in OR and WA.",
}
SALMONELLA = {**RECALL, "product_description": "Shelled eggs", "reason_for_recall": "Salmonella contamination"}


def test_keyword_matches_whole_words_in_product_or_reason():
    assert matches({"kind": "keyword", "value": "marinade"}, RECALL)
    assert matches({"kind": "keyword", "value": "WHEAT"}, RECALL)
    assert matches({"kind": "keyword", "value": "jug"}, RECALL)       # plural in the text
    assert matches({"kind": "keyword", "value": "egg"}, SALMONELLA)
    assert not matches({"kind": "keyword", "value": "salmon"}, SALMONELLA)  # not "salmonella"
    assert not matches({"kind": "keyword", "value": "peanut"}, RECALL)
    assert not matches({"kind": "keyword", "value": "  "}, RECALL)


def test_firm_matches_part_of_the_name():
    assert matches({"kind": "firm", "value": "joonsung"}, RECALL)
    assert not matches({"kind": "firm", "value": "general mills"}, RECALL)


def test_state_matches_firm_state_or_distribution():
    assert matches({"kind": "state", "value": "OR"}, RECALL)   # firm is in Oregon
    assert matches({"kind": "state", "value": "wa"}, RECALL)   # shipped to Washington
    assert not matches({"kind": "state", "value": "IN"}, RECALL)  # "in" is not Indiana
    assert not matches({"kind": "state", "value": "TX"}, RECALL)


@pytest.mark.parametrize("state, text, expected", [
    ("WI", "Nationwide", True),
    ("WI", "U.S. distribution nationwide. Foreign distribution to Canada.", True),
    ("WI", "IL, IN, MI, MN, MO, OH, PA, WI.", True),
    ("IN", "IL, IN, MI, MN, MO, OH, PA, WI.", True),
    ("WI", "Florida, Tennessee and Georgia", False),
    ("GA", "Florida, Tennessee and Georgia", True),
    ("VA", "Distributed in West Virginia only", False),
    ("WV", "Distributed in West Virginia only", True),
    ("KS", "Arkansas and Texas", False),
    ("OR", "PRODUCT WAS SHIPPED TO TEXAS OR OKLAHOMA", False),  # all capitals: OR is unclear
    ("OK", "PRODUCT WAS SHIPPED TO TEXAS OR OKLAHOMA", True),   # by name
    ("MD", "Retail stores in MD, VA and DC", True),
])
def test_distributed_in(state, text, expected):
    assert distributed_in(state, text) is expected


def test_matching_items_returns_only_the_hits():
    items = [{"kind": "keyword", "value": "wheat"}, {"kind": "state", "value": "TX"},
             {"kind": "firm", "value": "Joonsung"}]
    assert matching_items(items, RECALL) == [{"kind": "keyword", "value": "wheat"},
                                             {"kind": "firm", "value": "Joonsung"}]


def test_watchlist_crud(client):
    assert client.get("/api/watchlist").json() == []
    created = client.post("/api/watchlist", json={"kind": "keyword", "value": "  sesame   seeds "})
    assert created.status_code == 201
    assert created.json()["value"] == "sesame seeds"  # spaces tidied
    state = client.post("/api/watchlist", json={"kind": "state", "value": "wi"}).json()
    assert state["value"] == "WI"
    assert client.post("/api/watchlist", json={"kind": "state", "value": "WI"}).status_code == 409  # duplicate
    assert [item["kind"] for item in client.get("/api/watchlist").json()] == ["keyword", "state"]

    assert client.delete(f"/api/watchlist/{state['id']}").status_code == 204
    assert client.delete(f"/api/watchlist/{state['id']}").status_code == 404
    assert len(client.get("/api/watchlist").json()) == 1


@pytest.mark.parametrize("body", [
    {"kind": "color", "value": "red"}, {"kind": "keyword", "value": ""}, {"kind": "keyword", "value": "x"},
    {"kind": "state", "value": "Wisconsin"}, {"kind": "state", "value": "W1"}, {"kind": "keyword"},
    {"kind": "keyword", "value": "x" * 81},
])
def test_watchlist_rejects_bad_items(client, body):
    assert client.post("/api/watchlist", json=body).status_code == 422


def test_recent_matches_endpoint(client):
    assert client.get("/api/watchlist/matches").json() == []  # empty watchlist matches nothing
    client.post("/api/watchlist", json={"kind": "keyword", "value": "cinnamon"})
    client.post("/api/watchlist", json={"kind": "firm", "value": "blue bell"})
    found = client.get("/api/watchlist/matches").json()
    assert [(r["recall_number"], r["matched"][0]["kind"]) for r in found] == [
        ("F-1260-2024", "keyword"), ("F-0078-2020", "firm")]  # newest first
