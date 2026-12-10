"""Turn source text into the recipe format: ingredient lines, steps, timers, techniques, allergens.

Everything here is rule-based and deterministic, so it can be tested and never invents anything.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any

from .units import DATA, normalise_unit

_VULGAR = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅓": "1/3", "⅔": "2/3", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8",
           "⅕": "1/5", "⅖": "2/5", "⅗": "3/5", "⅘": "4/5", "⅙": "1/6", "⅚": "5/6"}
_NUMBER = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"
_QTY_RE = re.compile(rf"^(?:about |approx(?:\.|imately)? |~)?({_NUMBER})(?:\s*(?:-|–|—|to|or)\s*({_NUMBER}))?(?![\d/])\s*-?\s*", re.I)
_UNIT_RE = re.compile(r"^(fl\.? oz|fluid ounces?|[A-Za-z]+)\.?(?=[\s,(/]|$)")

SKIP_SECTIONS = re.compile(
    r"note|tip|variation|see also|reference|external|source|warning|nutrition|equipment|visual|serving suggestion|gallery|"
    r"history|glossary|storage|conversion", re.I)
_STEP_SECTIONS = re.compile(r"procedure|preparation|direction|method|instruction", re.I)


def _expand_fractions(text: str) -> str:
    for symbol, plain in _VULGAR.items():
        text = re.sub(rf"(\d)\s*{symbol}", rf"\1 {plain}", text).replace(symbol, plain)
    return text.replace("⁄", "/")


def _to_float(text: str) -> float:
    total = 0.0
    for part in text.split():
        if "/" in part:
            top, bottom = part.split("/")
            if int(bottom) == 0:
                return 0.0
            total += int(top) / int(bottom)
        else:
            total += float(part)
    return total


def parse_ingredient(line: str) -> dict[str, Any]:
    """'2 cups (240 g) flour, sifted' -> qty 2, unit cup, item flour, note '240 g; sifted'. `raw` is always kept."""
    raw = " ".join(line.split()).strip(" •*")
    text = _expand_fractions(raw)
    out: dict[str, Any] = {"raw": raw, "qty": None, "qty_max": None, "unit": None, "item": raw, "note": ""}
    match = _QTY_RE.match(text)
    if match:
        first = _to_float(match.group(1))
        if first <= 0:
            return out
        out["qty"] = first
        if match.group(2):
            upper = _to_float(match.group(2))
            if upper > first:
                out["qty_max"] = upper
        text = text[match.end():]
        unit_match = _UNIT_RE.match(text)
        if unit_match:
            unit = normalise_unit(unit_match.group(1).replace(".", ""))
            if unit and unit not in ("f", "c_temp"):
                out["unit"] = unit
                text = text[unit_match.end():].lstrip(" .")
    notes = []
    # Parenthesised text and alternatives straight after the amount ("/ 240 g") are notes, not part of the name.
    alt = re.match(rf"^/\s*({_NUMBER}\s*[A-Za-z]+)\s*", text)
    if alt:
        notes.append(alt.group(1))
        text = text[alt.end():]
    notes += [n.strip() for n in re.findall(r"\(([^()]*)\)", text) if n.strip()]
    text = re.sub(r"\([^()]*\)", " ", text)
    item, _, after = text.partition(",")
    if after and item.strip().lower() not in ("fresh", "large", "small", "medium", "ripe", "dried"):
        notes.append(after.strip())
    else:
        item = text
    item = re.sub(r"^\s*(?:of|ea\.?|each)\s+", "", " ".join(item.split()), flags=re.I).strip(" ,;.")
    if item:
        out["item"] = item
        out["note"] = "; ".join(notes)
    else:
        out.update(qty=None, qty_max=None, unit=None)
    return out


_TIME_RE = re.compile(
    rf"(?P<pre>every |each |\bper )?(?P<a>{_NUMBER})(?:\s*(?:-|–|—|to|or)\s*(?P<b>{_NUMBER}))?(?: more| additional| full)?"
    r"[\s-]*(?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?)\b", re.I)
_TIMER_VERBS = ["bake", "roast", "simmer", "boil", "fry", "sauté", "saute", "braise", "steam", "poach", "grill", "broil", "chill",
                "refrigerate", "freeze", "marinate", "soak", "rest", "rise", "proof", "prove", "knead", "cool", "stand", "cook",
                "blanch", "toast", "stew", "whisk", "stir", "beat", "mix", "reduce", "melt", "sit"]


def _seconds(value: str, unit: str) -> int:
    factor = 3600 if unit.lower().startswith("h") else 60 if unit.lower().startswith("m") else 1
    return round(_to_float(value) * factor)


def find_timers(step: str) -> list[dict[str, Any]]:
    """Timers mentioned in a step. Ranges use the shorter time, so the cook checks early rather than late."""
    text = _expand_fractions(step)
    timers: list[dict[str, Any]] = []
    for match in _TIME_RE.finditer(text):
        if match.group("pre") or re.search(r"(?:every|up to|within|last|final|first)\s*$", text[: match.start()], re.I):
            continue
        seconds = _seconds(match.group("a"), match.group("unit"))
        longest = _seconds(match.group("b"), match.group("unit")) if match.group("b") else None
        if not 20 <= seconds <= 24 * 3600:
            continue
        before = text[: match.start()].lower()
        found = [(before.rfind(verb), verb) for verb in _TIMER_VERBS if re.search(rf"\b{verb}", before)]
        label = max(found)[1].capitalize() if found else "Timer"
        timer = {"label": {"Saute": "Sauté", "Sit": "Rest", "Stand": "Rest"}.get(label, label), "seconds": seconds}
        if longest and longest > seconds:
            timer["max_seconds"] = longest
        if timer not in timers:
            timers.append(timer)
    return timers[:3]


def parse_duration(text: str | None) -> int | None:
    """Total minutes from '1 hour 30 minutes', 'Prep: 15 minutesBaking: 20 minutes', '1–2 hours'. Uses the upper bound."""
    if not text:
        return None
    text = _expand_fractions(str(text))
    total_label = re.search(r"total[^\d]*(.*)", text, re.I)
    total = 0.0
    for match in re.finditer(
        rf"({_NUMBER})(?:\s*(?:-|–|—|to)\s*({_NUMBER}))?\s*(days?|hours?|hrs?|h\b|minutes?|mins?|m\b)",
        total_label.group(1) if total_label else text, re.I,
    ):
        value = _to_float(match.group(2) or match.group(1))
        unit = match.group(3).lower()
        total += value * (1440 if unit.startswith("d") else 60 if unit.startswith("h") else 1)
    return round(total) or None


def parse_servings(text: str | None) -> int | None:
    """Servings as a number, only when the text is about people rather than pieces ('1 cake' is unknown)."""
    match = re.match(r"^(?:about|approx\.?|serves|makes)?\s*(\d+)(?:\s*(?:-|–|—|to)\s*\d+)?\s*(servings?|people|persons?|portions?)?\.?$",
                     " ".join(str(text or "").split()), re.I)
    return int(match.group(1)) if match and 0 < int(match.group(1)) <= 60 else None


def split_step(text: str, limit: int = 300) -> list[str]:
    """Keep each slide readable: long steps break at sentence ends into parts of roughly equal length."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return [text] if text else []
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    parts = -(-len(text) // limit)
    target = len(text) / parts
    out, current = [], ""
    for sentence in sentences:
        if current and len(current) + len(sentence) / 2 > target:
            out.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    return out + [current]


@lru_cache(maxsize=1)
def techniques() -> list[dict[str, Any]]:
    return json.loads((DATA / "techniques.json").read_text(encoding="utf-8"))["techniques"]


def find_techniques(step: str) -> list[str]:
    hits = []
    for technique in techniques():
        match = re.search(rf"(?<![\w-])(?:{technique['pattern']})(?![\w-])", step, re.I)
        if match:
            hits.append((match.start(), technique["slug"]))
    return [slug for _, slug in sorted(hits)][:3]


_STOP = set("a an the of and or for with fresh freshly ground dried chopped finely diced sliced minced large small medium whole "
            "to taste optional hot cold warm raw cooked plain white black red green yellow extra virgin more plus cut into "
            "pieces piece peeled grated all purpose unsalted salted pinch dash clove cloves sprig sprigs stick sticks can cans "
            "package handful bunch some about each good quality boneless skinless crushed powder powdered".split())


def _stem(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("oes"):
        return word[:-2]
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def _words(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-zà-ÿ]+", text.lower())]


_WEAK_FIRST = {"chicken", "beef", "vegetable", "olive", "brown", "golden", "sweet", "baking", "kosher", "sea"}


def link_ingredients(step: str, ingredients: list[dict[str, Any]]) -> list[int]:
    """Indexes of the ingredients a step mentions. Matches on the main noun ('onion' in 'yellow onion')."""
    if re.search(r"\ball (?:of )?(?:the )?(?:other )?ingredients\b", step, re.I):
        return list(range(len(ingredients)))
    step_words = set(_words(step))
    names_of = []
    for ingredient in ingredients:
        names = [w for w in _words(ingredient["item"]) if w not in _STOP and len(w) > 2]
        names_of.append(names or _words(ingredient["item"])[-1:])  # "black pepper" is all stop words; keep "pepper"
    linked = [
        i for i, names in enumerate(names_of)
        if names and (names[-1] in step_words or (len(names) > 1 and names[0] in step_words and names[0] not in _WEAK_FIRST))
    ]
    # "Stir in the brown sugar" shouldn't also list caster sugar: prefer ingredients whose full name appears.
    out = []
    for i in linked:
        noun = names_of[i][-1]
        rivals = [j for j in linked if names_of[j][-1] == noun]
        full = [j for j in rivals if set(_words(ingredients[j]["item"])) <= step_words]
        if not full or i in full:
            out.append(i)
    return out


_ALLERGENS = {
    "milk": r"milk|butter(?!nut|fly| bean)|cream(?! of tartar)|cheese|yogh?urt|parmesan|cheddar|mozzarella|gruy[eè]re|ricotta|ghee|buttermilk|paneer",
    "eggs": r"eggs?|mayonnaise|meringue",
    "wheat / gluten": r"(?<!rice )(?<!corn )(?<!almond )(?<!coconut )(?<!cassava )flour|bread\w*|pasta|spaghetti|noodles?|macaroni|semolina|couscous|barley|beer|soy sauce|filo|pastry|crackers?|bulgur",
    "fish": r"fish|salmon|tuna|cod|haddock|anchov\w+|halibut|trout|mackerel|sardines?|tilapia|worcestershire",
    "shellfish": r"shrimps?|prawns?|crabs?|lobsters?|crayfish|crawfish|mussels?|clams?|oysters?|scallops?|squid",
    "tree nuts": r"almonds?|walnuts?|pecans?|cashews?|hazelnuts?|pistachios?|macadamias?|marzipan|pine nuts?",
    "peanuts": r"peanuts?|groundnuts?",
    "soy": r"soya?|tofu|soybeans?|miso|tempeh|edamame",
    "sesame": r"sesame|tahini",
}


def find_allergens(ingredients: list[dict[str, Any]]) -> list[str]:
    text = " | ".join(i["raw"].lower() for i in ingredients)
    text = re.sub(r"(?:coconut|almond|soy|oat|rice) milk|(?:peanut|cocoa|shea|apple) butter", lambda m: m.group().split()[0], text)
    return [name for name, pattern in _ALLERGENS.items() if re.search(rf"\b(?:{pattern})\b", text)]


def build_recipe(lines: list[dict[str, str]]) -> dict[str, Any]:
    """Build ingredients and steps from labelled source lines ({text, line_type, section}).

    Raises ValueError with the reason when the page doesn't hold one complete recipe.
    """
    ingredients: list[dict[str, Any]] = []
    steps_raw: list[tuple[str, str]] = []
    equipment: list[str] = []
    notes: list[str] = []
    intro = ""
    step_heading = None
    for line in lines:
        text, kind, section = " ".join((line.get("text") or "").split()), line.get("line_type"), line.get("section") or ""
        if not text:
            continue
        if kind == "p" and not section and not intro and len(text) > 30:
            intro = text
        elif kind == "ul" and "equipment" in section.lower():
            equipment.append(text)
        elif kind in ("ul", "p") and re.search(r"note|tip|warning", section, re.I):
            notes.append(text)
        elif SKIP_SECTIONS.search(section):
            continue
        elif kind == "ol":
            if "ingredient" in section.lower():
                continue
            # Pages sometimes give the method twice ("brief" and "detailed"); keep the first.
            if _STEP_SECTIONS.search(section) and "(" in section:
                step_heading = step_heading or section
                if section != step_heading:
                    continue
            steps_raw.append((section, text))
        elif kind == "ul" and not _STEP_SECTIONS.search(section):
            heading = "" if re.match(r"ingredients?:?$", section, re.I) else section
            ingredients.append({**parse_ingredient(text), "section": heading})
    if not steps_raw:
        steps_raw = [(l.get("section") or "", l["text"]) for l in lines
                     if l.get("line_type") in ("ul", "p") and _STEP_SECTIONS.search(l.get("section") or "") and l.get("text")]
    if len(ingredients) < 2:
        raise ValueError("fewer than 2 ingredients")
    steps = []
    for section, text in steps_raw:
        heading = "" if _STEP_SECTIONS.match(section) else section
        for part in split_step(text):
            steps.append({"n": len(steps) + 1, "section": heading, "text": part, "timers": find_timers(part),
                          "techniques": find_techniques(part), "ingredients": link_ingredients(part, ingredients)})
    if len(steps) < 2:
        raise ValueError("fewer than 2 steps")
    if len(steps) > 40:
        raise ValueError("more than 40 steps")
    return {"intro": intro, "ingredients": ingredients, "steps": steps, "equipment": equipment, "notes": notes[:12],
            "allergens": find_allergens(ingredients)}
