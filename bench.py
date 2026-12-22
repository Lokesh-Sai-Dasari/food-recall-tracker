"""Measure search latency by firing many different, realistic queries at the API.

    python bench.py                 # start a server on the full database, 1,000 queries
    python bench.py --smoke         # start a server on data/smoke.db, 50 queries
    python bench.py --url http://127.0.0.1:8000   # use a server that is already running
"""
import argparse
import json
import math
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
TERMS = [
    "peanut", "milk", "listeria", "salmonella", "ice cream", "cheese", "spinach", "salad", "undeclared",
    "chicken salad", "almond", "glass", "metal", "cookie", "chocolate", "tuna", "sesame", "hummus",
    "frozen", "organic", "walnut", "soy sauce", "bread", "granola", "flour", "onion", "cantaloupe",
    "sprouts", "dietary supplement", "cinnamon", "lead", "yogurt", "pistachio", "salmon", "shrimp",
    "tahini", "peanut butter", "egg", "wheat", "sandwich", "plastic", "mango", "cumin", "pasta",
    "tortilla", "queso fresco", "smoked fish", "apple", "protein bar", "tea", "candy", "sulfites",
    "yellow 5", "kratom", "botulinum", "hepatitis", "cucumber", "pet", "granola bar", "baby food",
]
STATES = ["CA", "TX", "IL", "NY", "WI", "WA", "FL", "MI", "OH", "OR", "NJ", "PA", "MA", "MN", "MD", "GA"]
CLASSES = ["Class I", "Class II", "Class III"]
CATEGORIES = ["undeclared_allergen", "listeria", "salmonella", "foreign_material", "mislabeling"]
FIRMS = ["foods", "farms", "dairy", "bakery", "seafood", "produce", "kitchen", "inc"]


def make_query(rng: random.Random) -> tuple[str, dict]:
    """Return (kind, params) for one query, mixing the ways people would use the search page."""
    def filters(max_count: int) -> dict:
        options = [("state", rng.choice(STATES)), ("classification", rng.choice(CLASSES)),
                   ("category", rng.choice(CATEGORIES)), ("status", rng.choice(["Ongoing", "Terminated"]))]
        chosen = dict(rng.sample(options, rng.randint(1, max_count)))
        if rng.random() < 0.3:
            year = rng.randint(2012, 2026)
            chosen.update(date_from=f"{year}-01-01", date_to=f"{year + rng.randint(0, 2)}-12-31")
        return chosen

    roll = rng.random()
    if roll < 0.40:
        return "text", {"q": rng.choice(TERMS)}
    if roll < 0.65:
        return "text+filters", {"q": rng.choice(TERMS), **filters(2)}
    if roll < 0.85:
        return "filters", filters(3)
    if roll < 0.95:
        return "firm", {"firm": rng.choice(FIRMS), **(filters(1) if rng.random() < 0.5 else {})}
    return "deep page", {"q": rng.choice(TERMS[:10]), "page": rng.randint(5, 40)}


def percentile(sorted_values: list[float], p: float) -> float:
    """Nearest-rank percentile: the smallest sample that at least p percent of samples do not exceed."""
    return sorted_values[max(0, math.ceil(p / 100 * len(sorted_values)) - 1)]


def summarize(times_ms: list[float]) -> dict:
    ordered = sorted(times_ms)
    return {"count": len(ordered), "p50_ms": round(percentile(ordered, 50), 2),
            "p95_ms": round(percentile(ordered, 95), 2), "p99_ms": round(percentile(ordered, 99), 2),
            "mean_ms": round(sum(ordered) / len(ordered), 2), "max_ms": round(ordered[-1], 2)}


def run(url: str, n: int, seed: int) -> dict:
    rng = random.Random(seed)
    by_kind: dict[str, list[float]] = {}
    errors = empty = 0
    distinct = set()
    with httpx.Client(base_url=url, timeout=30) as client:
        rows = client.get("/health").json()["recalls"]
        client.get("/api/recalls", params={"q": "warm up"})  # first request pays one-off start-up costs
        started = time.perf_counter()
        for _ in range(n):
            kind, params = make_query(rng)
            distinct.add(json.dumps(params, sort_keys=True))
            t0 = time.perf_counter()
            response = client.get("/api/recalls", params=params)
            by_kind.setdefault(kind, []).append((time.perf_counter() - t0) * 1000)
            errors += response.status_code != 200
            empty += response.status_code == 200 and response.json()["total"] == 0
        elapsed = time.perf_counter() - started
    everything = [t for times in by_kind.values() for t in times]
    return {"url": url, "rows_in_database": rows, "queries": n, "distinct_queries": len(distinct),
            "errors": errors, "queries_with_no_results": empty, "seconds": round(elapsed, 2),
            "requests_per_second": round(n / elapsed, 1), "overall": summarize(everything),
            "by_kind": {kind: summarize(times) for kind, times in sorted(by_kind.items())}}


def start_server(db_file: Path) -> tuple[subprocess.Popen, str]:
    """Start the API on a free local port and wait until /health answers."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "recalls.api:app", "--port", str(port), "--log-level", "warning"],
        cwd=ROOT, env={**os.environ, "RECALLS_DB": str(db_file)}, stderr=subprocess.DEVNULL)
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{url}/health", timeout=1).status_code == 200:
                return server, url
        except httpx.HTTPError:
            time.sleep(0.1)
    server.terminate()
    raise RuntimeError("the server did not start")


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark the search endpoint.")
    parser.add_argument("--url", help="base URL of a running server (default: start one)")
    parser.add_argument("--n", type=int, default=1000, help="number of queries")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--smoke", action="store_true", help="50 queries against data/smoke.db")
    args = parser.parse_args()
    n = 50 if args.smoke else args.n

    server = None
    url = args.url
    if not url:
        data = Path(os.environ.get("RECALLS_DATA_DIR", ROOT / "data"))
        server, url = start_server(data / ("smoke.db" if args.smoke else "recalls.db"))
    try:
        result = run(url, n, args.seed)
    finally:
        if server:
            server.terminate()
            server.wait(timeout=10)
    (ROOT / "out").mkdir(exist_ok=True)
    out_file = ROOT / "out" / ("bench_smoke.json" if args.smoke else "bench.json")
    out_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
