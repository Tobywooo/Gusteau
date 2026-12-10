"""Convert `Cooking techniques.xlsx` to backend/gusteau/data/techniques.json.

Usage: python scripts/build_techniques.py
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from openpyxl import load_workbook

REPO = Path(__file__).resolve().parents[1]
SOURCE = REPO / "Cooking techniques.xlsx"
TARGET = REPO / "backend" / "gusteau" / "data" / "techniques.json"
COLUMNS = ["name", "category", "how_it_works", "heat", "best_for", "skill", "medium", "equipment", "tip"]
SAFETY = "https://www.fsis.usda.gov/food-safety/safe-food-handling-and-preparation/food-safety-basics/safe-temperature-chart"

# How each technique appears in recipe steps, when it isn't simply the name plus -ing/-ed.
PATTERNS = {
    "saute": r"saut(?:e|é)(?:s|d|ed|ing|ing)?", "stir-fry": r"stir[- ]fr(?:y|ied|ying)", "sear": r"sear(?:ed|ing)?",
    "pan-fry": r"pan[- ]fr(?:y|ied|ying)", "shallow-fry": r"shallow[- ]fr(?:y|ied|ying)",
    "deep-fry": r"deep[- ](?:fat )?fr(?:y|ied|ying)", "sweat": r"sweat(?:ed|ing)?", "confit": r"confit",
    "roast": r"roast(?:ed|ing)? (?:in|for|until|the|at)", "bake": r"bak(?:e|ed|ing) (?:in|for|until|at|the)",
    "toast": r"toast (?:the|in|until|for)|toasting", "smoke-barbecue": r"barbecue|smoker",
    "rotisserie": r"rotisserie|spit[- ]roast\w*", "gratinate": r"au gratin|gratinat\w+|gratin[eé]",
    "steam": r"steam(?:ed|ing)? (?:for|the|until|over|in)", "en-papillote": r"en papillote",
    "bain-marie": r"bain[- ]marie|double boiler|(?<!ice )(?<!cold )water bath", "pressure-cook": r"pressure[- ]cook\w*",
    "reduce": r"reduce (?:by|until|the (?:sauce|liquid|wine|stock))|until reduced", "fricassee": r"fricass[eé]e",
    "temper": r"temper(?:ed|ing)? (?:the|in)", "caramelize": r"carameli[sz]\w*", "flambe": r"flamb[eé]\w*|ignite",
    "glaze": r"glaze (?:the|with)|brush with .{0,20}glaze", "cure": r"cure (?:for|the|in)", "brine": r"brin(?:e|ed|ing)",
    "braise": r"brais(?:e|ed|ing)", "baste": r"bast(?:e|ed|ing)", "marinate": r"marinat\w+",
    "pickle": r"pickl(?:e|ing) (?:for|the|in)", "ferment": r"ferment\w*", "ceviche": r"ceviche", "stew": r"stew (?:for|the|until)",
    "emulsify": r"emulsif\w+", "sous-vide": r"sous[- ]vide", "deglaze": r"deglaz\w+", "boil": r"boil(?:ed|ing)?",
    "simmer": r"simmer(?:ed|ing)?", "poach": r"poach(?:ed|ing)?", "blanch": r"blanch(?:ed|ing)?",
    "parboil": r"par[- ]?boil\w*", "scald": r"scald(?:ed|ing)?", "blacken": r"blacken\w*", "grill": r"grill(?:ed|ing)? (?:the|for|until|over)",
    "broil": r"broil(?:ed|ing)?", "pan-roast": r"pan[- ]roast\w*", "air-fry": r"air[- ]fr(?:y|yer|ied|ying)", "slow-cook": r"slow[- ]cook\w*",
}


def slugify(name: str) -> str:
    name = re.sub(r"\(.*?\)|\".*?\"", "", name)
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def main() -> None:
    sheet = load_workbook(SOURCE, read_only=True)["Techniques"]
    techniques = []
    for row in sheet.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        item = dict(zip(COLUMNS, (str(v or "").strip() for v in row), strict=False))
        item["slug"] = slugify(item["name"])
        item["pattern"] = PATTERNS.get(item["slug"], re.escape(item["name"].lower()))
        techniques.append(item)
    missing = set(PATTERNS) - {t["slug"] for t in techniques}
    assert not missing, f"patterns for unknown techniques: {missing}"
    payload = {"source": "Cooking techniques.xlsx (project reference sheet)", "safety_reference": SAFETY, "techniques": techniques}
    TARGET.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Wrote {len(techniques)} techniques to {TARGET.relative_to(REPO)}")


if __name__ == "__main__":
    main()
