import json
import sys
from pathlib import Path

import pytest

from recalls.classify import CATEGORY_LABELS, classify

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from eval_classifier import evaluate  # noqa: E402

EXAMPLES = [
    ("Product may be contaminated with Listeria monocytogenes.", "listeria", []),
    ("Potential Salmonella contamination.", "salmonella", []),
    ("Product is recalled due to potential contamination with E.coli O26.", "e_coli", []),
    ("Un-eviscerated fish may be contaminated with Clostridia botulinum.", "other_pathogen", []),
    ("Undeclared wheat and soy", "undeclared_allergen", ["soy", "wheat"]),
    ("Label does not declare walnuts in English", "undeclared_allergen", ["tree nuts"]),
    ("Product may contain undeclared peanuts.", "undeclared_allergen", ["peanut"]),
    ("Bubble tea powders contain undeclared allergens.", "undeclared_allergen", []),
    ("Undeclared Yellow #5", "undeclared_additive", []),
    ("Product contains undeclared sulfites.", "undeclared_additive", []),
    ("Potential metal fragments.", "foreign_material", []),
    ("Elevated lead levels in cinnamon", "chemical_contaminant", []),
    ("Products were not held at an appropriate temperature.", "temperature_processing", []),
    ("Cumin mislabeled as cinnamon", "mislabeling", []),
    ("Possible fermentation.", "other", []),
    ("", "other", []),
]


@pytest.mark.parametrize("reason, category, allergens", EXAMPLES)
def test_examples(reason, category, allergens):
    assert classify(reason) == (category, allergens)


def test_germs_win_over_allergen_words():
    # Peanut butter is the food here, not an undeclared allergen.
    reason = "Peanut butter products were made using peanut butter recalled for Salmonella."
    assert classify(reason) == ("salmonella", [])


def test_salmon_is_not_salmonella():
    assert classify("Smoked salmon label does not declare soy")[0] == "undeclared_allergen"


def test_ice_cream_with_plastic_is_foreign_material_not_milk():
    assert classify("Milk chocolate bars may contain pieces of plastic.")[0] == "foreign_material"


def test_every_category_has_a_label():
    categories = {classify(reason)[0] for reason, _, _ in EXAMPLES}
    assert categories == set(CATEGORY_LABELS)


def test_agreement_with_hand_labelled_sample():
    """The rules must keep agreeing with the 100 hand-labelled real records."""
    sample = json.loads((ROOT / "tests" / "fixtures" / "labelled_sample.json").read_text(encoding="utf-8"))
    assert len(sample) == 100
    assert all(row["category"] in CATEGORY_LABELS for row in sample)
    result = evaluate(sample)
    assert result["category_agreement"] >= 0.90, result["misses"]
