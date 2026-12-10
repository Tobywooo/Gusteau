"""Quantities: scaling, kitchen-friendly formatting, and unit conversion. All arithmetic lives here, not in the model."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .errors import ValidationError

DATA = Path(__file__).parent / "data"

UNIT_ALIASES = {
    "tsp": ["tsp", "tsps", "teaspoon", "teaspoons"],
    "tbsp": ["tbsp", "tbsps", "tbs", "tablespoon", "tablespoons"],
    "cup": ["cup", "cups", "c"],
    "fl oz": ["fl oz", "fluid ounce", "fluid ounces"],
    "pint": ["pint", "pints", "pt"],
    "quart": ["quart", "quarts", "qt"],
    "gallon": ["gallon", "gallons", "gal"],
    "ml": ["ml", "milliliter", "milliliters", "millilitre", "millilitres", "cc"],
    "cl": ["cl", "centiliter", "centilitre", "centilitres"],
    "dl": ["dl", "deciliter", "decilitre", "decilitres"],
    "l": ["l", "liter", "liters", "litre", "litres"],
    "g": ["g", "gram", "grams", "gramme", "grammes", "gr"],
    "kg": ["kg", "kgs", "kilogram", "kilograms", "kilo", "kilos"],
    "oz": ["oz", "ounce", "ounces"],
    "lb": ["lb", "lbs", "pound", "pounds"],
    "f": ["f", "fahrenheit", "degrees fahrenheit", "°f"],
    "c_temp": ["celsius", "degrees celsius", "°c", "centigrade"],
}
_LOOKUP = {alias: unit for unit, aliases in UNIT_ALIASES.items() for alias in aliases}
_ML = {"tsp": 4.92892, "tbsp": 14.7868, "cup": 236.588, "fl oz": 29.5735, "pint": 473.176, "quart": 946.353,
       "gallon": 3785.41, "ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0}
_G = {"g": 1.0, "kg": 1000.0, "oz": 28.3495, "lb": 453.592}
_FRACTIONS = [(1 / 8, "⅛"), (1 / 4, "¼"), (1 / 3, "⅓"), (3 / 8, "⅜"), (1 / 2, "½"), (5 / 8, "⅝"), (2 / 3, "⅔"),
              (3 / 4, "¾"), (7 / 8, "⅞")]
_METRIC = {"g", "kg", "ml", "cl", "dl", "l"}


def normalise_unit(unit: str) -> str | None:
    text = unit.strip()
    if text == "T":
        return "tbsp"
    if text == "C":
        return "c_temp"
    return _LOOKUP.get(text.lower().rstrip("."))


def format_quantity(value: float | None, unit: str | None = None) -> str:
    """1.5 -> '1½'; metric amounts stay decimal."""
    if value is None:
        return ""
    if unit in _METRIC or value >= 20:
        rounded = round(value) if value >= 10 else round(value, 1)
        return f"{rounded:g}"
    whole = int(value)
    rest = value - whole
    if rest < 0.04:
        return str(whole) if whole else f"{value:.2g}"
    if rest > 0.96:
        return str(whole + 1)
    nearest, symbol = min(_FRACTIONS, key=lambda f: abs(f[0] - rest))
    if abs(nearest - rest) <= 0.045:
        return f"{whole or ''}{symbol}"
    return f"{value:.2g}"


def format_ingredient(ingredient: dict, factor: float = 1.0) -> str:
    """The amount to show, scaled. Lines without a parsed quantity are shown exactly as written."""
    qty = ingredient.get("qty")
    if qty is None:
        return ""
    unit = ingredient.get("unit")
    text = format_quantity(qty * factor, unit)
    if ingredient.get("qty_max"):
        text += f"–{format_quantity(ingredient['qty_max'] * factor, unit)}"
    if unit:
        plural = unit == "cup" and (ingredient.get("qty_max") or qty) * factor > 1
        text += f" {unit}{'s' if plural else ''}"
    return text


@lru_cache(maxsize=1)
def _densities() -> dict[str, float]:
    return json.loads((DATA / "densities.json").read_text(encoding="utf-8"))["grams_per_cup"]


def grams_per_ml(ingredient: str) -> float | None:
    words = set(re.findall(r"[a-z]+", ingredient.lower()))
    words |= {w[:-1] for w in words if w.endswith("s")}
    best = None
    for name, grams in _densities().items():
        parts = set(name.split())
        if parts <= words and (best is None or len(parts) > best[0]):
            best = (len(parts), grams)
    return best[1] / _ML["cup"] if best else None


def convert(quantity: float, from_unit: str, to_unit: str, ingredient: str = "") -> dict:
    source, target = normalise_unit(from_unit), normalise_unit(to_unit)
    if {source, target} & {"f", "c_temp"}:  # "C" next to a temperature means Celsius, not cups
        source = "c_temp" if from_unit.strip().lower() == "c" else source
        target = "c_temp" if to_unit.strip().lower() == "c" else target
    if not source or not target:
        raise ValidationError(f"I don't know how to convert {from_unit} to {to_unit}.")
    approximate = False
    if source == target:
        result = quantity
    elif source == "f" and target == "c_temp":
        result = (quantity - 32) * 5 / 9
    elif source == "c_temp" and target == "f":
        result = quantity * 9 / 5 + 32
    elif source in _ML and target in _ML:
        result = quantity * _ML[source] / _ML[target]
    elif source in _G and target in _G:
        result = quantity * _G[source] / _G[target]
    elif (source in _ML and target in _G) or (source in _G and target in _ML):
        density = grams_per_ml(ingredient)
        if density is None:
            raise ValidationError(
                f"Converting between volume and weight needs a known ingredient, and '{ingredient or 'none'}' isn't in "
                "the density table."
            )
        approximate = True
        if source in _ML:
            result = quantity * _ML[source] * density / _G[target]
        else:
            result = quantity * _G[source] / density / _ML[target]
    else:
        raise ValidationError(f"{from_unit} and {to_unit} measure different things.")
    names = {"c_temp": "°C", "f": "°F"}
    shown = f"{result:.0f}" if target in names or result >= 10 else format_quantity(result, target)
    return {"result": round(result, 2), "unit": names.get(target, target), "display": f"{shown} {names.get(target, target)}",
            "approximate": approximate}
