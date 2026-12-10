"""The conversation loop: build the prompt, stream the model's reply, run its tool calls, and emit events."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import model_api, recipes, tools
from .context import Context
from .errors import GusteauError, ValidationError

log = logging.getLogger(__name__)
PROMPTS = Path(__file__).parent / "prompts"
CUISINE_PACKS = {"French": "french", "English": "english", "British": "english"}
MAX_ROUNDS = 3
MAX_QUESTION = 1000
# "Double it and tell me when the wine is reduced": the action alone doesn't answer these.
TWO_PART = re.compile(r"\b(?:and|then|also|but|how|why|what (?:do|does|should|if|is|are)|when|which|can|should)\b", re.I)


@lru_cache(maxsize=16)
def _prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8").strip()


def _pack_for(state: tools.State, question: str) -> str | None:
    cuisine = (state.recipe or {}).get("cuisine", "")
    if cuisine in CUISINE_PACKS:
        return CUISINE_PACKS[cuisine]
    lowered = question.lower()
    return next((pack for name, pack in CUISINE_PACKS.items() if name.lower() in lowered), None)


def describe_state(state: tools.State) -> str:
    if not state.recipe:
        lines = ["No recipe is open. Help the cook find one."]
    else:
        recipe = recipes.scale(state.recipe, factor=state.scale)
        total = len(recipe["steps"])
        lines = [f"# Open recipe: {recipe['title']} ({recipe['cuisine'] or 'cuisine not listed'})",
                 f"Serves: {recipe['scaled_servings'] or 'not listed'}. Total minutes: {recipe['total_minutes'] or 'not listed'}.",
                 f"Possible allergens detected: {', '.join(recipe['allergens']) or 'none detected'}."]
        if recipe["cautions"]:
            lines.append("Food-safety notes shown to the cook: " + " ".join(recipe["cautions"]))
        if abs(state.scale - 1) > 0.01:
            lines.append(f"The cook scaled it by {state.scale:g}. Ingredient amounts below are scaled; amounts in step text are not.")
        lines.append("Ingredients:")
        for item in recipe["ingredients"]:
            note = f" ({item['note']})" if item["note"] and state.scale == 1 else ""
            lines.append(f"- {item['amount']} {item['item']}{note}" if item["amount"] else f"- {item['raw']}")
        lines.append("Steps:")
        lines += [f"{s['n']}. {s['text']}" for s in recipe["steps"]]
        where = f"step {state.step} of {total}" if state.step else "the preparation slide, before step 1"
        lines.append(f"The cook is looking at {where}.")
    if state.timers:
        lines.append("Running timers: " + "; ".join(
            f"{t.get('label')}, {tools.say_duration(max(0, int(t.get('remaining') or 0)))} left" for t in state.timers[:8]) + ".")
    return "\n".join(lines)


def build_messages(state: tools.State, history: list[dict[str, Any]], question: str) -> list[dict[str, Any]]:
    pack = _pack_for(state, question)
    system = [_prompt("system"), _prompt("fundamentals")]
    if pack:
        system.append(_prompt(f"cuisines/{pack}"))
    system.append(describe_state(state))
    messages: list[dict[str, Any]] = [{"role": "system", "content": "\n\n".join(system)}]
    for number, turn in enumerate(history):
        content = turn["content"]
        # Replay past tool calls as tool calls. With only the spoken words, the model learns to say "done" without acting.
        calls = [{"id": f"past_{number}_{i}", "type": "function", "function": {"name": t["name"], "arguments": t["arguments"] or "{}"}}
                 for i, t in enumerate(turn.get("tools") or [])]
        if calls:
            messages.append({"role": "assistant", "content": None, "tool_calls": calls})
            messages += [{"role": "tool", "tool_call_id": call["id"], "content": json.dumps({"ok": past["ok"]})}
                         for call, past in zip(calls, turn["tools"], strict=True)]
        if turn.get("results"):
            shown = "; ".join(f"{i}. {r['title']}" for i, r in enumerate(turn["results"], 1))
            content = f"{content}\n(Results shown: {shown})"
        messages.append({"role": turn["role"], "content": content})
    messages.append({"role": "user", "content": question})
    return messages


def load_state(ctx: Context, body: dict[str, Any], history: list[dict[str, Any]]) -> tools.State:
    recipe = ctx.store.get_recipe(body["recipe_id"]) if body.get("recipe_id") else None
    try:
        step = int(body.get("step") or 0)
        scale = float(body.get("scale") or 1)
    except (TypeError, ValueError) as exc:
        raise ValidationError("step and scale must be numbers.") from exc
    timers = [t for t in body.get("timers") or [] if isinstance(t, dict)]
    results = next((t["results"] for t in reversed(history) if t.get("results")), [])
    return tools.State(recipe, max(0, min(step, len(recipe["steps"]) if recipe else 0)), min(max(scale, 0.1), 20), timers, results)


def reply(ctx: Context, state: tools.State, history: list[dict[str, Any]], question: str) -> Iterator[dict[str, Any]]:
    """Yield {"type": "text" | "action" | "done"} events for one question. Doesn't save anything."""
    messages = build_messages(state, history, question)
    said = ""
    used: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    for round_number in range(MAX_ROUNDS):
        turn = model_api.ChatTurn()
        offered = tools.available(state) if round_number < MAX_ROUNDS - 1 else None  # the last round must answer
        first = True
        for piece in model_api.chat_stream(ctx.settings, messages, offered, turn):
            if first and said and not said[-1].isspace():
                piece = " " + piece.lstrip()
            first = False
            said += piece
            yield {"type": "text", "text": piece}
        if not turn.tool_calls:
            break

        messages.append({"role": "assistant", "content": turn.text or None, "tool_calls": [
            {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments or "{}"}} for c in turn.tool_calls]})
        outcomes = []
        for number, call in enumerate(turn.tool_calls):
            outcome = tools.run(ctx, state, call.name, call.arguments) if number < 4 else tools.Outcome({"error": "Too many calls."})
            log.info("tool %s ok=%s", call.name, "error" not in outcome.result)
            used.append({"name": call.name, "arguments": call.arguments, "ok": "error" not in outcome.result})
            outcomes.append(outcome)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(outcome.result, ensure_ascii=False)})
            if outcome.action:
                if outcome.action["type"] == "show_results":
                    results = outcome.action["results"]
                yield {"type": "action", "action": outcome.action}

        # Moving a slide or setting a timer needs no second model call: the screen shows it, and the confirmation is known.
        if not TWO_PART.search(question) and all(o.action and o.action["type"] != "show_results" for o in outcomes):
            confirmation = " ".join(o.say for o in outcomes if o.say)
            if confirmation and not turn.text.strip():
                said += confirmation
                yield {"type": "text", "text": confirmation}
            break
    if not said.strip() and not used:
        said = "Sorry, I didn't catch that. Could you say it again?"
        yield {"type": "text", "text": said}
    yield {"type": "done", "text": said.strip(), "tools": used, "results": results}


def chat(ctx: Context, user: str, session_id: str, body: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """Answer a question in a session, streaming events, then save both turns."""
    question = " ".join(str(body.get("question") or "").split())
    if not question:
        raise ValidationError("Ask a question.")
    if len(question) > MAX_QUESTION:
        raise ValidationError(f"Questions can be at most {MAX_QUESTION} characters.")
    ctx.store.get_session(user, session_id)
    turns = ctx.settings.chat_history_turns
    history = ctx.store.list_messages(session_id)[-2 * turns:] if turns else []
    state = load_state(ctx, body, history)

    def events() -> Iterator[dict[str, Any]]:
        try:
            for event in reply(ctx, state, history, question):
                if event["type"] == "done":
                    ctx.store.add_message(session_id, "user", question)
                    ctx.store.add_message(session_id, "assistant", event["text"] or "(Done.)", event["results"], event["tools"])
                yield event
        except GusteauError as exc:
            log.error("%s: %s", type(exc).__name__, exc)
            yield {"type": "error", "error": "I can't answer right now. Keep cooking with the buttons, and try me again in a moment."}
        except Exception:
            log.exception("Chat failed")
            yield {"type": "error", "error": "Something went wrong. Please try that again."}

    return events()  # the checks above run before the response starts, so bad requests still get a proper status code
