"""The assistant's tools.

Data tools run here and return JSON to the model. Screen tools (steps, timers, servings, opening a recipe) are checked here
and sent to the browser as actions, because the browser owns the live cooking state.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from . import recipes
from .context import Context
from .errors import GusteauError, ValidationError
from .recipes import plain
from .units import convert


def _tool(name: str, description: str, properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    parameters = {"type": "object", "properties": properties or {}, "required": required or []}
    return {"type": "function", "function": {"name": name, "description": description, "parameters": parameters}}


_TEXT, _INT, _NUM = {"type": "string"}, {"type": "integer"}, {"type": "number"}

FIND_TOOLS = [
    _tool("search_recipes", "Find recipes in the database by dish, ingredients or style. Always use this to find recipes.",
          {"query": {**_TEXT, "description": "Dish or ingredients, e.g. 'onion soup'"},
           "cuisine": {**_TEXT, "description": "Only if the cook names one, e.g. French"},
           "max_minutes": {**_INT, "description": "Only if the cook gives a time limit"}}, ["query"]),
    _tool("open_recipe", "Open a recipe on screen, by its title or its number in the last search results.",
          {"recipe": _TEXT}, ["recipe"]),
    _tool("lookup_technique", "Get the reference entry for a cooking technique.", {"name": _TEXT}, ["name"]),
    _tool("find_substitute", "Look up substitutes for a missing ingredient.", {"ingredient": _TEXT}, ["ingredient"]),
    _tool("convert_units", "Convert an amount or temperature. Volume to weight needs the ingredient.",
          {"quantity": _NUM, "from_unit": _TEXT, "to_unit": _TEXT, "ingredient": _TEXT}, ["quantity", "from_unit", "to_unit"]),
    _tool("start_timer", "Start a kitchen timer.",
          {"label": {**_TEXT, "description": "Short name, e.g. Chicken"}, "seconds": _INT}, ["label", "seconds"]),
    _tool("cancel_timer", "Cancel a running timer.", {"label": _TEXT}, ["label"]),
]
COOK_TOOLS = [
    _tool("next_step", "Show the next step."),
    _tool("prev_step", "Show the previous step."),
    _tool("goto_step", "Show a specific step.", {"step": _INT}, ["step"]),
    _tool("scale_recipe", "Change how many servings the recipe makes, or multiply it.",
          {"servings": _INT, "multiplier": {**_NUM, "description": "Use 2 for double, 0.5 for half"}}),
]


@dataclass
class State:
    """What the browser says is on screen."""

    recipe: dict[str, Any] | None = None
    step: int = 0  # 0 is the preparation slide
    scale: float = 1.0
    timers: list[dict[str, Any]] = field(default_factory=list)
    results: list[dict[str, Any]] = field(default_factory=list)  # last search results, in display order


@dataclass
class Outcome:
    result: dict[str, Any]
    action: dict[str, Any] | None = None
    say: str = ""  # spoken confirmation if the model said nothing itself


def available(state: State) -> list[dict[str, Any]]:
    return FIND_TOOLS + (COOK_TOOLS if state.recipe else [])


def say_duration(seconds: int) -> str:
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((hours, "hour"), (minutes, "minute"), (secs, "second")) if n]
    return " and ".join(parts[:2]) or "0 seconds"


def run(ctx: Context, state: State, name: str, arguments: str) -> Outcome:
    """Run one tool call. Problems come back as an error result, so the model can correct itself or explain."""
    try:
        args = json.loads(arguments or "{}")
        if not isinstance(args, dict):
            raise ValueError
    except ValueError:
        return Outcome({"error": "Arguments must be a JSON object."})
    handler = _HANDLERS.get(name)
    if handler is None or not any(t["function"]["name"] == name for t in available(state)):
        return Outcome({"error": f"The tool {name} isn't available right now."})
    try:
        return handler(ctx, state, args)
    except GusteauError as exc:
        return Outcome({"error": str(exc)})
    except (KeyError, TypeError, ValueError):
        return Outcome({"error": "Missing or invalid arguments."})


def _search(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    query, cuisine = str(args["query"]), str(args.get("cuisine") or "").strip().title()
    minutes = int(args.get("max_minutes") or 0) or None
    found = recipes.search(ctx, query, cuisine=cuisine, max_minutes=minutes, top=5)
    note = "The results are shown on screen. Mention one or two by name."
    if not found and (cuisine or minutes):
        # Most recipes don't list a cuisine or a time, so a strict filter can hide good matches.
        found = recipes.search(ctx, f"{cuisine} {query}".strip(), top=5)
        note = "Nothing matched every filter. These are the closest; many recipes don't list a time or cuisine."
    state.results = [{k: r[k] for k in ("id", "title", "cuisine", "total_minutes", "image_url")} for r in found]
    listing = [{"number": i, "title": r["title"], "cuisine": r["cuisine"] or "not listed",
                "minutes": r["total_minutes"] or "not listed", "summary": (r["summary"] or "")[:140]}
               for i, r in enumerate(found, 1)]
    if not found:
        note = "The database has nothing like that. Say so; don't make one up."
    return Outcome({"results": listing, "note": note}, {"type": "show_results", "results": state.results} if found else None)


def _open(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    wanted = str(args["recipe"]).strip()
    match = None
    if re.fullmatch(r"#?\d{1,2}", wanted):
        number = int(wanted.lstrip("#"))
        match = state.results[number - 1] if 1 <= number <= len(state.results) else None
    if match is None:
        name = plain(wanted)
        match = next((r for r in state.results if name and name in plain(r["title"])), None)
    if match is None:
        found = recipes.search(ctx, wanted, top=5)
        words = set(name.split())
        match = next((r for r in found if words and words <= set(plain(r["title"]).split())), None)
        if match is None:
            return Outcome({"error": "No recipe has that title.", "closest": [r["title"] for r in found]})
    return Outcome({"opened": match["title"]}, {"type": "open_recipe", "recipe_id": match["id"], "title": match["title"]},
                   f"Opening {match['title']}.")


def _technique(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    found = recipes.find_technique(str(args["name"]))
    return Outcome(found or {"error": "No reference entry. Answer from the fundamentals and say it's general guidance."})


def _substitute(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    found = recipes.find_substitute(str(args["ingredient"]))
    if found:
        return Outcome({"options": found["options"], "note": "Suggestions; results will differ a little from the original."})
    return Outcome({"options": [], "note": "Not in the substitutions table. You may suggest one, clearly labelled as your suggestion."})


def _convert(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    return Outcome(convert(float(args["quantity"]), str(args["from_unit"]), str(args["to_unit"]), str(args.get("ingredient") or "")))


def _goto(state: State, step: int) -> Outcome:
    total = len(state.recipe["steps"])
    if step > total:
        return Outcome({"error": f"There are only {total} steps, and the cook is on step {state.step}."})
    if step < 0:
        return Outcome({"error": "This is already the first slide."})
    state.step = step
    text = state.recipe["steps"][step - 1]["text"] if step else "Preparation: gather and measure the ingredients."
    return Outcome({"now_showing": step, "text": text}, {"type": "goto_step", "step": step})


def _start_timer(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    seconds = int(args["seconds"])
    if not 5 <= seconds <= 48 * 3600:
        raise ValidationError("Timers can run from 5 seconds to 48 hours.")
    label = " ".join(str(args["label"]).split())[:40] or "Timer"
    return Outcome({"started": label, "seconds": seconds}, {"type": "start_timer", "label": label, "seconds": seconds},
                   f"{label}: timer set for {say_duration(seconds)}.")


def _cancel_timer(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    words = set(plain(str(args["label"])).split()) - {"timer", "the"}
    labels = [str(t.get("label", "")) for t in state.timers]
    match = next((x for x in labels if words & set(plain(x).split())), labels[0] if len(labels) == 1 else None)
    if match is None:
        return Outcome({"error": "No timer with that name is running.", "running": labels})
    return Outcome({"cancelled": match}, {"type": "cancel_timer", "label": match}, f"Cancelled the {match} timer.")


def _scale(ctx: Context, state: State, args: dict[str, Any]) -> Outcome:
    servings = int(args["servings"]) if args.get("servings") else None
    factor = float(args["multiplier"]) if args.get("multiplier") and not servings else None
    if not servings and not factor:
        raise ValidationError("Give servings or a multiplier.")
    state.scale = recipes.scale(state.recipe, servings, factor)["scale"]
    target = f"{servings} servings" if servings else f"{factor:g} times the recipe"
    return Outcome({"scaled_to": target, "note": "Amounts inside the step text still show the original recipe."},
                   {"type": "set_scale", "scale": state.scale},
                   f"Amounts now show {target}. Any amounts written inside the steps are still for the original recipe.")


_HANDLERS = {
    "search_recipes": _search, "open_recipe": _open, "lookup_technique": _technique, "find_substitute": _substitute,
    "convert_units": _convert, "start_timer": _start_timer, "cancel_timer": _cancel_timer, "scale_recipe": _scale,
    "next_step": lambda ctx, state, args: _goto(state, state.step + 1),
    "prev_step": lambda ctx, state, args: _goto(state, state.step - 1),
    "goto_step": lambda ctx, state, args: _goto(state, int(args["step"])),
}
