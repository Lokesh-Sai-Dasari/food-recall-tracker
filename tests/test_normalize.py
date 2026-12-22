from recalls.normalize import clean, normalize, parse_date


def test_clean_collapses_whitespace():
    assert clean("  Item # 010851,\t1/40 CT   Created\nFresh ") == "Item # 010851, 1/40 CT Created Fresh"
    assert clean(None) == ""


def test_parse_date():
    assert parse_date("20261027") == "2026-10-27"
    assert parse_date("") is None
    assert parse_date(None) is None
    assert parse_date("20261340") is None  # month 13 does not exist
    assert parse_date("10/27/2026") is None


def test_normalize_real_record(raw_records):
    raw = next(r for r in raw_records if r["recall_number"] == "H-0264-2027")
    row = normalize(raw)
    assert row["report_date"] == "2026-12-16"
    assert row["recall_initiation_date"] == "2026-10-27"
    assert row["termination_date"] is None  # the recall is still open
    assert row["state"] == "OR"
    assert row["classification"] == "Class II"
    assert row["category"] == "undeclared_allergen"
    assert row["allergens"] == "soy,wheat"  # read from the reason text only
    assert "  " not in row["product_description"]  # the source has a double space here


def test_normalize_handles_odd_values():
    row = normalize({"recall_number": " F-1-2020 ", "state": "n/a", "classification": "class i",
                     "status": "ongoing", "reason_for_recall": "Potential Salmonella contamination."})
    assert row["recall_number"] == "F-1-2020"
    assert row["state"] == ""  # 'N/A' is how the source marks foreign firms
    assert row["classification"] == "Class I"
    assert row["status"] == "Ongoing"
    assert row["category"] == "salmonella"
    assert row["product_description"] == "" and row["report_date"] is None


def test_unknown_classification_is_kept_separate():
    assert normalize({"classification": "Not Yet Classified"})["classification"] == "Not Yet Classified"
    assert normalize({"classification": ""})["classification"] == "Not Yet Classified"
