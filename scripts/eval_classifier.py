"""Compare the keyword rules with the hand-labelled sample and print the agreement.

    python scripts/eval_classifier.py
"""
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from recalls.classify import classify  # noqa: E402


def evaluate(sample: list[dict]) -> dict:
    """Return category agreement, allergen agreement and the list of disagreements."""
    misses, per_label, per_label_hit = [], Counter(), Counter()
    allergen_rows = allergen_exact = 0
    for row in sample:
        category, allergens = classify(row["reason_for_recall"])
        per_label[row["category"]] += 1
        if category == row["category"]:
            per_label_hit[category] += 1
        else:
            misses.append({"recall_number": row["recall_number"], "label": row["category"],
                           "rules": category, "reason": row["reason_for_recall"][:120]})
        if row["category"] == category == "undeclared_allergen":
            allergen_rows += 1
            allergen_exact += sorted(allergens) == sorted(row["allergens"])
    n, agree = len(sample), len(sample) - len(misses)
    # Wilson 95% interval: how far the true agreement could be from what 100 records show.
    z, p = 1.96, agree / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {
        "n": n,
        "category_agree": agree,
        "category_agreement": round(p, 3),
        "category_agreement_95_interval": [round(centre - half, 3), round(centre + half, 3)],
        "allergen_rows": allergen_rows,
        "allergen_exact": allergen_exact,
        "per_label": {label: f"{per_label_hit[label]}/{count}" for label, count in sorted(per_label.items())},
        "misses": misses,
    }


if __name__ == "__main__":
    path = ROOT / "tests" / "fixtures" / "labelled_sample.json"
    print(json.dumps(evaluate(json.loads(path.read_text(encoding="utf-8"))), indent=2))
