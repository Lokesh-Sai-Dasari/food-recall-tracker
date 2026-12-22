"""Turn one raw openFDA record into a clean row for the recalls table."""
import re
from datetime import datetime

from .classify import classify

CLASSIFICATIONS = {"class i": "Class I", "class ii": "Class II", "class iii": "Class III"}


def clean(value) -> str:
    """Collapse runs of whitespace (the source has tabs and double spaces) and trim."""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def parse_date(value) -> str | None:
    """'20261027' -> '2026-10-27'. Anything that is not a real date becomes None."""
    try:
        return datetime.strptime(str(value or "").strip(), "%Y%m%d").date().isoformat()
    except ValueError:
        return None


def state_code(value) -> str:
    """Upper-case the state; the source writes 'N/A' for foreign firms, which becomes ''."""
    state = clean(value).upper()
    return "" if state == "N/A" else state


def normalize(raw: dict) -> dict:
    """Clean every field, turn dates into ISO format and add the reason category."""
    category, allergens = classify(raw.get("reason_for_recall", ""))
    return {
        "recall_number": clean(raw.get("recall_number")),
        "event_id": clean(raw.get("event_id")),
        "status": clean(raw.get("status")).title(),
        "classification": CLASSIFICATIONS.get(clean(raw.get("classification")).lower(), "Not Yet Classified"),
        "recalling_firm": clean(raw.get("recalling_firm")),
        "city": clean(raw.get("city")),
        "state": state_code(raw.get("state")),
        "country": clean(raw.get("country")),
        "product_description": clean(raw.get("product_description")),
        "product_quantity": clean(raw.get("product_quantity")),
        "reason_for_recall": clean(raw.get("reason_for_recall")),
        "distribution_pattern": clean(raw.get("distribution_pattern")),
        "code_info": clean(raw.get("code_info")),
        "voluntary_mandated": clean(raw.get("voluntary_mandated")),
        "recall_initiation_date": parse_date(raw.get("recall_initiation_date")),
        "center_classification_date": parse_date(raw.get("center_classification_date")),
        "report_date": parse_date(raw.get("report_date")),
        "termination_date": parse_date(raw.get("termination_date")),
        "category": category,
        "allergens": ",".join(allergens),
    }
