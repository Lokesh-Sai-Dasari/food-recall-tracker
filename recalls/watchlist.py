"""Decide whether a recall matches something on the watchlist.

A watchlist item is {"kind": "keyword" | "firm" | "state", "value": "..."}.
"""
import re

STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana",
    "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri",
    "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "PR": "Puerto Rico", "RI": "Rhode Island",
    "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah",
    "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin",
    "WY": "Wyoming",
}
# Two-letter codes that are also English words. In ALL-CAPS sentences they are not trusted.
AMBIGUOUS_CODES = {"IN", "OR", "ME", "OK", "HI", "OH"}


def distributed_in(state: str, distribution: str) -> bool:
    """True if the free-text distribution pattern says the product reached `state`."""
    if re.search(r"nation ?wide|all 50 states", distribution, re.I):
        return True
    name = STATE_NAMES.get(state)
    if name and re.search(rf"(?<!West )\b{name}\b", distribution, re.I):
        return True
    # A code counts only in capitals and standing alone: "Distributed in OR and WA" names
    # Oregon, and the lower-case "in" is not Indiana.
    shouting = distribution.isupper() and re.search(r"[A-Z]{4}", distribution)
    if shouting and state in AMBIGUOUS_CODES:
        return False
    return re.search(rf"(?<![A-Za-z]){state}(?![A-Za-z])", distribution) is not None


def matches(item: dict, recall: dict) -> bool:
    """Does one watchlist item match one recall row?"""
    value = item["value"].strip().lower()
    if not value:
        return False
    if item["kind"] == "keyword":
        # Whole words only (plus a plural ending), so "salmon" does not match "salmonella".
        text = f"{recall['product_description']} {recall['reason_for_recall']}".lower()
        return re.search(rf"\b{re.escape(value)}(?:e?s)?\b", text) is not None
    if item["kind"] == "firm":
        return value in recall["recalling_firm"].lower()
    if item["kind"] == "state":
        state = value.upper()
        return recall["state"] == state or distributed_in(state, recall["distribution_pattern"])
    return False


def matching_items(items: list[dict], recall: dict) -> list[dict]:
    """The watchlist items that match this recall, as {"kind", "value"} pairs."""
    return [{"kind": item["kind"], "value": item["value"]} for item in items if matches(item, recall)]
