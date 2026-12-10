import json

import pytest

from gusteau import agent, model_api, tools
from gusteau.errors import ModelAPIError, NotFoundError, ValidationError

USER = "u" * 32


@pytest.fixture
def model(monkeypatch):
    """Script the model: each entry is (text, [(tool, args)]). Records the messages it was sent."""
    script, seen = [], []

    def fake(settings, messages, offered, turn):
        seen.append({"messages": [dict(m) for m in messages], "tools": offered})
        text, calls = script.pop(0)
        turn.tool_calls = [model_api.ToolCall(f"c{i}", n, json.dumps(a) if isinstance(a, dict) else a) for i, (n, a) in enumerate(calls)]
        for word in text.split(" ") if text else []:
            turn.text += word + " "
            yield word + " "

    monkeypatch.setattr(model_api, "chat_stream", fake)
    return script, seen


def ask(ctx, question, **body):
    session = body.pop("session", None) or ctx.store.create_session(USER, {"timers": []})["id"]
    return list(agent.chat(ctx, USER, session, {"question": question, **body})), session


def test_navigation_acts_without_a_second_model_call(ctx, recipe, model):
    script, seen = model
    script.append(("", [("next_step", {})]))
    events, _ = ask(ctx, "next", recipe_id=recipe["id"], step=1)
    assert events[0] == {"type": "action", "action": {"type": "goto_step", "step": 2}}
    assert events[-1]["type"] == "done" and len(seen) == 1


def test_cannot_go_past_the_last_step(ctx, recipe, model):
    script, _ = model
    script += [("", [("next_step", {})]), ("That was the last step.", [])]
    events, _ = ask(ctx, "next", recipe_id=recipe["id"], step=3)
    assert [e["type"] for e in events if e["type"] == "action"] == []
    assert events[-1]["text"] == "That was the last step."


def test_timer_confirmation_is_spoken(ctx, model):
    script, _ = model
    script.append(("", [("start_timer", {"label": "Pasta", "seconds": 600})]))
    events, _ = ask(ctx, "ten minute pasta timer")
    assert events[0]["action"] == {"type": "start_timer", "label": "Pasta", "seconds": 600}
    assert events[-1]["text"] == "Pasta: timer set for 10 minutes."


def test_two_part_requests_also_get_an_answer(ctx, recipe, model):
    script, seen = model
    script += [("", [("next_step", {})]), ("Until it coats a spoon.", [])]
    events, _ = ask(ctx, "next, and how do I know the sauce is thick enough?", recipe_id=recipe["id"], step=1)
    assert events[0]["action"]["step"] == 2 and events[-1]["text"] == "Until it coats a spoon." and len(seen) == 2


def test_past_tool_calls_are_replayed(ctx, recipe, model):
    """Without this the model claims actions it never took."""
    script, seen = model
    script += [("", [("next_step", {})]), ("", [("next_step", {})])]
    _, session = ask(ctx, "next", recipe_id=recipe["id"], step=1)
    ask(ctx, "next", recipe_id=recipe["id"], step=2, session=session)
    past = [m for m in seen[-1]["messages"] if m.get("tool_calls")]
    assert past[0]["tool_calls"][0]["function"]["name"] == "next_step"


def test_bad_tool_calls_become_errors_not_crashes(ctx, recipe, model):
    script, seen = model
    script += [("", [("start_timer", "{not json"), ("made_up_tool", {}), ("goto_step", {})]), ("Sorry, which step?", [])]
    events, _ = ask(ctx, "do things", recipe_id=recipe["id"])
    results = [json.loads(m["content"]) for m in seen[-1]["messages"] if m["role"] == "tool"]
    assert len(results) == 3 and all("error" in r for r in results)
    assert events[-1]["text"] == "Sorry, which step?"


def test_search_shows_results_and_relaxes_filters(ctx, model):
    script, seen = model
    script += [("", [("search_recipes", {"query": "soup", "cuisine": "Martian"})]), ("How about Onion Soup?", [])]
    events, _ = ask(ctx, "martian soup")
    assert events[0]["action"]["results"][0]["title"] == "Onion Soup"
    assert "every filter" in seen[-1]["messages"][-1]["content"]


def test_prompt_holds_the_recipe_and_cuisine_pack(recipe):
    messages = agent.build_messages(tools.State(recipe, 2, 2.0), [], "hi")
    system = messages[0]["content"]
    assert "Mother sauces" in system and "step 2 of 3" in system and "8 onions" in system and "165°F" in system


def test_model_failure_is_reported_kindly(ctx, monkeypatch):
    def broken(*_):
        raise ModelAPIError("http://secret-host failed")
        yield

    monkeypatch.setattr(model_api, "chat_stream", broken)
    events, _ = ask(ctx, "hello")
    assert events[-1]["type"] == "error" and "secret-host" not in events[-1]["error"]


def test_bad_requests_fail_before_streaming(ctx):
    session = ctx.store.create_session(USER, {"timers": []})["id"]
    with pytest.raises(ValidationError):
        agent.chat(ctx, USER, session, {"question": " "})
    with pytest.raises(NotFoundError):  # someone else's session
        agent.chat(ctx, "x" * 32, session, {"question": "hi"})
