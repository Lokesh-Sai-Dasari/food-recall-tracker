"""Sort a recall's free-text reason into one plain category, using keyword rules anyone can read.

`classify(reason)` returns (category, allergens). The rules are tried from top to bottom
and the first one that matches wins, so the order below is the priority order.
"""
import re

# The nine major US food allergens (plus coconut, which FDA counted as a tree nut until 2025).
ALLERGENS = {
    "milk": r"milk|dairy|whey|casein\w*|cheese|lactose",
    "egg": r"eggs?",
    "peanut": r"peanuts?",
    "tree nuts": r"tree ?nuts?|almonds?|walnuts?|pecans?|cashews?|pistachios?|hazelnuts?|macadamias?"
                 r"|pine ?nuts?|brazil nuts?|coconuts?|nuts",
    "soy": r"soy|soya|soybeans?",
    "wheat": r"wheat|gluten",
    "fish": r"fish|anchov\w+|salmon|tuna|cod|pollock",
    "shellfish": r"shellfish|shrimps?|crabs?|lobsters?|crustaceans?|crawfish",
    "sesame": r"sesame|tahini",
}
ALLERGEN_PATTERNS = {name: re.compile(rf"\b(?:{words})\b", re.I) for name, words in ALLERGENS.items()}

# Strong wording: the text talks about the label or the ingredient list.
UNDECLARED = (r"declar|label|not list|listed|listing|contains? statement|ingredient (?:statement|list)"
              r"|(?:does|did|do) not (?:state|include|have|indicate|mention)|lacks?\b|missing|omit")
# Weak wording: only counts when an allergen is named and no earlier rule matched.
MAY_CONTAIN = r"contain|cross[- ]contact|traces? of|contaminat|presence of|found (?:in|inside)"

# (category, pattern, needs_allergen) in priority order. Germs come first because they are the
# most serious. A row with needs_allergen=True only matches if the text also names an allergen.
RULES = [
    ("listeria", r"listeri|\bL\.? ?mono", False),
    ("salmonella", r"salmonel", False),
    ("e_coli", r"\bE\.? ?coli\b|escherichia|\bSTEC\b|O157", False),
    ("other_pathogen", r"botulin|botulism|hepatitis|cyclospora|norovirus|cronobacter|staphylococc|\bstaph\b"
                       r"|bacillus|vibrio|campylobacter|cepacia|burkholderia|pseudomonas|clostridi"
                       r"|pathogen|bacteria|microbial|microbiological|microorganism|coliform", False),
    ("undeclared_allergen", UNDECLARED, True),
    ("foreign_material", r"foreign|physical (?:contamina|hazard)|metal|steel|plastic|glass|rubber"
                         r"|\bwood(?:en)?\b|\bstones?\b|fragments?|shards?|\bwire|extraneous|\bpits?\b"
                         r"|\bshells?\b|\bbones?\b", False),
    ("undeclared_allergen", MAY_CONTAIN, True),
    ("undeclared_additive", r"sul(?:f|ph)it|sulfur dioxide|fd ?& ?c|tartrazine|\bdyes?\b"
                            r"|(?:yellow|red|blue|green) ?(?:#|no\.? ?|number ?)?\d"
                            r"|colou?r(?:s|ing| additive)?\b", False),
    ("undeclared_allergen", r"allerg", False),  # "undeclared allergens" with none named
    ("chemical_contaminant", r"\blead\b|arsenic|cadmium|mercury|heavy metals?|aflatoxin|patulin|pesticide"
                             r"|herbicide|fungicide|\bppm\b|histamine|scombro|chemical|sanitizer"
                             r"|cleaning solution|sildenafil|tadalafil|sibutramine|undeclared drug"
                             r"|drug ingredient|toxin|residue|melamine|chloramphenicol|nitrofuran"
                             r"|ethylene oxide|cyclamate|elevated levels?|excess\w* (?:levels?|amounts?)"
                             r"|(?:unapproved|unsafe) (?:food |color )?additive|dietary ingredient"
                             r"|prohibited substance|dimethyl|\bDM[AH]A\b|kratom", False),
    ("temperature_processing", r"temperature|refrigerat|under.?process|pasteuri[sz]|process deviation"
                               r"|scheduled process|low.acid|acidified|\bHACCP\b|\bpH\b|water activity"
                               r"|steril|\bseals?\b|\bseams?\b|swell|swollen|bloat|leak|spoil|mold|mould|yeast"
                               r"|\bc?GMPs?\b|manufacturing practice|sanitary|sanitation|rodent|filth|insect"
                               r"|\bpests?\b|not (?:properly )?cooked|undercook|thaw|cooler|freezer"
                               r"|off.?(?:odor|taste|flavor)|un-?eviscerated", False),
    ("mislabeling", r"mislabel|misbrand|label|declar|nutrition|ingredient statement|mis-?packag"
                    r"|(?:incorrect|wrong) (?:package|packaging|product|carton|lid|upc)"
                    r"|unapproved|not approved|claims?\b|standard of identity", False),
]
RULE_PATTERNS = [(name, re.compile(pattern, re.I), needs) for name, pattern, needs in RULES]

CATEGORY_LABELS = {
    "undeclared_allergen": "Undeclared allergen",
    "listeria": "Listeria",
    "salmonella": "Salmonella",
    "e_coli": "E. coli",
    "other_pathogen": "Other germs (botulism, hepatitis A, ...)",
    "foreign_material": "Foreign material",
    "undeclared_additive": "Undeclared sulfites or color",
    "chemical_contaminant": "Chemical, drug or unapproved ingredient",
    "temperature_processing": "Temperature, processing or sanitation",
    "mislabeling": "Mislabeling (not an allergen)",
    "other": "Other",
}


def find_allergens(reason: str) -> list[str]:
    """Allergens named in the text, in the fixed order of ALLERGENS."""
    return [name for name, pattern in ALLERGEN_PATTERNS.items() if pattern.search(reason)]


def classify(reason: str) -> tuple[str, list[str]]:
    """Return (category, allergens). `allergens` is empty unless the category is undeclared_allergen."""
    reason = reason or ""
    allergens = find_allergens(reason)
    for name, pattern, needs_allergen in RULE_PATTERNS:
        if pattern.search(reason) and (allergens or not needs_allergen):
            return name, allergens if name == "undeclared_allergen" else []
    return "other", []
