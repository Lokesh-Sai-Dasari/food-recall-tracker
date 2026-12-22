"""Print the data findings quoted in RESULTS.md, straight from the database.

    python scripts/findings.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from recalls import db, search  # noqa: E402


def share(part: int, whole: int) -> str:
    return f"{part:,} ({100 * part / whole:.1f}%)"


def main() -> None:
    conn = db.connect()
    stats = search.stats(conn)
    total, events = stats["total"], stats["events"]
    print(f"Product records: {total:,}   recall events: {events:,}   "
          f"report dates: {stats['first_report_date']} to {stats['last_report_date']}")
    print(f"Products per event: mean {total / events:.1f}")
    for row in conn.execute(
            "SELECT event_id, recalling_firm, category, COUNT(*) AS n, MIN(report_date) AS first FROM recalls "
            "GROUP BY event_id ORDER BY n DESC LIMIT 3"):
        print(f"  largest event: {row['n']} products, {row['recalling_firm']}, {row['category']}, {row['first']}")

    print("\nClass (products | events)")
    for row in stats["by_class"]:
        print(f"  {row['classification']:<20} {share(row['recalls'], total):>16} | {share(row['events'], events):>14}")

    print("\nReason category (products | events | products per event | share of its products that are Class I)")
    for row in stats["by_category"]:
        print(f"  {row['label']:<40} {share(row['recalls'], total):>16} | {share(row['events'], events):>14}"
              f" | {row['recalls'] / row['events']:4.1f} | {100 * row['class_i'] / row['recalls']:.1f}% Class I")

    allergen = next(row for row in stats["by_category"] if row["category"] == "undeclared_allergen")
    print("\nAllergens named in undeclared-allergen recalls (products | events); one recall can name several")
    for row in stats["by_allergen"]:
        print(f"  {row['allergen']:<12} {share(row['recalls'], allergen['recalls']):>16} | "
              f"{share(row['events'], allergen['events']):>14}")

    print("\nBy year, share of recall EVENTS (and Class I share of events)")
    per_year: dict[str, dict[str, int]] = {}
    for row in stats["category_by_year"]:
        per_year.setdefault(row["year"], {})[row["category"]] = row["events"]
    class_i_events = dict(conn.execute(
        "SELECT substr(report_date, 1, 4), COUNT(DISTINCT event_id) FROM recalls "
        "WHERE classification = 'Class I' GROUP BY 1").fetchall())
    sesame = dict(conn.execute(
        "SELECT substr(report_date, 1, 4), COUNT(DISTINCT event_id) FROM recalls "
        "WHERE category = 'undeclared_allergen' AND (',' || allergens || ',') LIKE '%,sesame,%' GROUP BY 1").fetchall())
    print("  year  events  allergen  listeria  salmonella  foreign  class I  sesame events")
    for row in stats["by_year"]:
        year, n, cats = row["year"], row["events"], per_year[row["year"]]
        pct = lambda key: f"{100 * cats.get(key, 0) / n:5.1f}%"
        print(f"  {year}  {n:6,}  {pct('undeclared_allergen'):>8}  {pct('listeria'):>8}  {pct('salmonella'):>10}  "
              f"{pct('foreign_material'):>7}  {100 * class_i_events.get(year, 0) / n:6.1f}%  {sesame.get(year, 0):>6}")

    print("\nTop 5 states by recalling firm (products):",
          ", ".join(f"{row['state']} {row['recalls']:,}" for row in stats["by_state"][:5]))
    (ROOT / "out").mkdir(exist_ok=True)
    (ROOT / "out" / "stats.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
