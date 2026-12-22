"""Paths and constants. Everything that can change between machines is an environment variable."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_URL = "https://api.fda.gov/food/enforcement.json"
USER_AGENT = "food-recall-tracker/1.0"  # generic on purpose: no personal details in any request
FIRST_YEAR = 2012  # openFDA food enforcement reports start in June 2012
PAGE_LIMIT = 1000  # the API's maximum page size


def data_dir() -> Path:
    return Path(os.environ.get("RECALLS_DATA_DIR", ROOT / "data"))


def db_path() -> Path:
    return Path(os.environ.get("RECALLS_DB", data_dir() / "recalls.db"))
