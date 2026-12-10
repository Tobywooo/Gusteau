"""Finding, opening and scaling recipes, plus technique and substitution lookups."""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from functools import lru_cache
from typing import Any

from . import model_api, parsing
from .context import Context
from .errors import ModelAPIError, ValidationError
from .search_index import build_filter
from .units import DATA, format_ingredient

MAX_PAGE = 48


def search(ctx: Context, query: str = "", cuisine: str = "", course: str = "", max_minutes: int | None = None, top: int = 24,
           skip: int = 0) -> list[dict[str, Any]]:
    query = " ".join((query or "").split())[:200]
    top = max(1, min(top, MAX_PAGE))
    mode = ctx.settings.retrieval_mode
    vector = None
    if query and mode != "keyword":
        try:
            vector = model_api.embed(ctx.settings, [query])[0]
        except ModelAPIError:
            mode = "keyword"  # search still works if the embedding model is down
    return ctx.index.search(query, vector, mode, build_filter(cuisine, course, max_minutes), top, max(0, skip))


NOT_MEAT = re.compile(r"stock|broth|bouillon|seasoning|soup|fat|bone|egg|sauce|powder|cube", re.I)
CAUTIONS = [  # (pattern in the title, ingredients, steps and notes, what to tell the cook)
    (r"\bcanning\b|water[- ]bath canner|\bsterili[sz]ed? (?:\w+ ){0,3}jars|process (?:the )?jars",
     "This recipe mentions jars or canning. Don't store it at room temperature on this recipe's word. "
     "Keep it in the fridge, or follow a tested canning recipe."),
    (r"\bpink salt\b|curing salt|saltpet|prague powder|sodium nitrit",
     "Curing salt must be weighed exactly. Check the amount against a tested curing recipe."),
    (r"\bceviche\b|\bsashimi\b|\bgravlax\b|\bsushi\b|\bpickled herring\b",
     "Acid and salt don't kill parasites. If the fish is served raw or cured, use fish that was frozen for parasite control."),
    (r"\btartare\b", "Raw meat and eggs can carry harmful bacteria. Avoid this dish if you're pregnant, older or unwell."),
    (r"dried (?:red )?kidney beans?",
     "Soak dried kidney beans at least 5 hours, drain, then boil them hard for 30 minutes. A slow cooker alone isn't enough."),
    (r"wild mushrooms?|\bforag", "Only use wild plants or mushrooms that an expert has identified."),
]


def cautions(recipe: dict[str, Any]) -> list[str]:
    """Food-safety notes the source may leave out. Detected by key words, so this can miss things."""
    text = " ".join([recipe["title"], *(i["raw"] for i in recipe["ingredients"]), *(s["text"] for s in recipe["steps"]),
                     *recipe.get("notes", [])]).lower()
    found = [note for pattern, note in CAUTIONS if re.search(pattern, text)]
    items = [i["raw"].lower() for i in recipe["ingredients"] if not NOT_MEAT.search(i["raw"])]
    if any(re.search(r"\b(?:chicken|turkey|duck|goose|poultry)\b", item) for item in items):
        found.append("Cook poultry to 165°F (74°C) in the thickest part.")
    if any(re.search(r"\b(?:ground|minced) (?:\w+ )?(?:beef|pork|lamb|veal|meat)\b|\bhamburger\b|\bsausages?\b", item) for item in items):
        found.append("Cook ground meat and sausages to 160°F (71°C).")
    return found


def scale(recipe: dict[str, Any], servings: int | None = None, factor: float | None = None) -> dict[str, Any]:
    """Return a copy with display amounts for the requested servings. The stored recipe never changes."""
    if servings is not None:
        if not recipe.get("servings"):
            raise ValidationError("This recipe doesn't say how many it serves, so it can only be halved or doubled.")
        if not 1 <= servings <= 100:
            raise ValidationError("Servings must be between 1 and 100.")
        factor = servings / recipe["servings"]
    factor = factor or 1.0
    if not 0.1 <= factor <= 20:
        raise ValidationError("That scale is outside the supported range.")
    out = copy.deepcopy(recipe)
    out["scale"] = round(factor, 4)
    out["scaled_servings"] = servings or (round(recipe["servings"] * factor) if recipe.get("servings") else None)
    out["cautions"] = cautions(recipe)
    for ingredient in out["ingredients"]:
        ingredient["amount"] = format_ingredient(ingredient, factor)
    return out


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def find_technique(name: str) -> dict[str, Any] | None:
    wanted = plain(name)
    if not wanted:
        return None
    found = None
    for technique in parsing.techniques():
        if wanted in (plain(technique["slug"]), plain(technique["name"])):
            found = technique
            break
        if found is None and (re.search(rf"\b(?:{technique['pattern']})\b", name, re.I) or plain(technique["slug"]) in wanted):
            found = technique
    return {k: v for k, v in found.items() if k != "pattern"} if found else None


@lru_cache(maxsize=1)
def _substitutions() -> list[dict[str, Any]]:
    return json.loads((DATA / "substitutions.json").read_text(encoding="utf-8"))["substitutions"]


def find_substitute(ingredient: str) -> dict[str, Any] | None:
    words = {w.rstrip("s") for w in plain(ingredient).split()}
    best = None
    for entry in _substitutions():
        for name in [entry["ingredient"], *entry["aliases"]]:
            parts = {w.rstrip("s") for w in plain(name).split()}
            if parts and parts <= words and (best is None or len(parts) > best[0]):
                best = (len(parts), entry)
    return best[1] if best else None
