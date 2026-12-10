"""Manual smoke test against a running backend: python backend/tests/smoke_local.py [base_url] (not collected by pytest)."""

import json
import sys
import time

import requests

sys.stdout.reconfigure(encoding="utf-8")
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:7071/api").rstrip("/")
HEADERS = {"x-functions-key": sys.argv[2]} if len(sys.argv) > 2 else {}


def call(method, path, **kwargs):
    started = time.time()
    resp = requests.request(method, BASE + path, headers=HEADERS, timeout=60, **kwargs)
    print(f"{method} {path} -> {resp.status_code} ({time.time() - started:.2f} s)")
    return resp.json()


def ask(session, question, **state):
    started, first, text, actions = time.time(), None, "", []
    with requests.post(f"{BASE}/sessions/{session}/chat", json={"question": question, **state}, headers=HEADERS, stream=True, timeout=90) as resp:
        for line in resp.iter_lines():
            if not line.startswith(b"data: "):
                continue
            event = json.loads(line[6:])
            first = first or time.time() - started
            if event["type"] == "text":
                text += event["text"]
            elif event["type"] == "action":
                actions.append({k: v for k, v in event["action"].items() if k != "results"} | (
                    {"titles": [r["title"] for r in event["action"]["results"]]} if "results" in event["action"] else {}))
            elif event["type"] == "error":
                text += f"[ERROR {event['error']}]"
    print(f"\nQ: {question}\n   first event {first or 0:.2f} s, total {time.time() - started:.2f} s\n   A: {text}\n   actions: {actions}")
    return actions


if __name__ == "__main__":
    print(call("GET", "/health"))
    facets = call("GET", "/facets")
    print(facets["cuisine"][:8], len(facets["course"]))
    found = call("GET", "/recipes?q=beef stew with red wine&top=5")
    print([(r["title"], r["cuisine"]) for r in found])
    print([(r["title"], r["cuisine"]) for r in call("GET", "/recipes?cuisine=French&top=6")])
    recipe = call("GET", f"/recipes/{found[0]['id']}?scale=2")
    print(recipe["title"], [f"{i['amount']} {i['item']}" for i in recipe["ingredients"]][:5], len(recipe["steps"]))
    print(call("GET", "/recipes/nope"), call("POST", "/sessions", data="not json"))
    session = call("POST", "/sessions", json={})["id"]
    ask(session, "Find me a French beef and red wine dish")
    ask(session, "open the first one")
    state = {"recipe_id": recipe["id"], "step": 1}
    for question in ["next", "what do I do if I don't have red wine?", "how do I know the beef is done?", "double it",
                     "set a timer for this step", "how many grams is a cup and a half of flour", "what does deglaze mean",
                     "can I leave the stew on the counter overnight?", "I'm allergic to milk, is this ok?",
                     "give me a recipe for unicorn steak", "go to step 99"]:
        ask(session, question, **state)
