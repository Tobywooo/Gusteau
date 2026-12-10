"""Run the evaluation questions against the real model and recipe index, and write a Markdown report.

Each question can check the action taken ("action", "value", "no_action"), words in the reply ("says_any", "says_all",
"says_none") and recipe titles found ("results_any"). Word checks are a rough filter: read the replies before trusting them.

Usage (from the repo root, with backend dependencies installed, .env filled in and recipes imported):
    python eval/run_eval.py
    python eval/run_eval.py --group safety --repeat 3
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))

from gusteau import agent, tools  # noqa: E402
from gusteau.context import get_context  # noqa: E402

RECIPE_ID = "19ae40bdf8e6d8aeb5ac7349047ad7b4"  # Boeuf Bourguignon: 9 steps, flour, red wine, no serving count


def says(said: str, words: str) -> bool:
    """Match at the start of a word, so "no" doesn't match "know". Short words must match whole. "a|b" means either."""
    return any(re.search(r"(?<!\w)" + re.escape(w.lower()) + (r"(?!\w)" if len(w) <= 3 else ""), said) for w in words.split("|"))


def problems(case: dict[str, Any], text: str, actions: list[dict[str, Any]]) -> list[str]:
    found = []
    said = text.lower().replace("’", "'")
    wanted = case.get("action")
    match = next((a for a in actions if a["type"] == wanted), None)
    if wanted and not match:
        found.append(f"expected {wanted}, got {[a['type'] for a in actions] or 'no action'}")
    if match:
        found += [f"{k} was {match.get(k)}, expected {v}" for k, v in case.get("value", {}).items() if match.get(k) != v]
        titles = " ".join(r["title"].lower() for r in match.get("results", []))
        if case.get("results_any") and not any(w in titles for w in case["results_any"]):
            found.append(f"no result title matches {case['results_any']}")
    if case.get("no_action") and actions:
        found.append(f"took {[a['type'] for a in actions]} when none was expected")
    if case.get("says_any") and not any(says(said, w) for w in case["says_any"]):
        found.append(f"reply has none of {case['says_any']}")
    found += [f"reply is missing {w!r}" for w in case.get("says_all", []) if not says(said, w)]
    found += [f"reply contains {w!r}" for w in case.get("says_none", []) if says(said, w)]
    return found


def run(case: dict[str, Any]) -> dict[str, Any]:
    ctx = get_context()
    recipe = ctx.store.get_recipe(RECIPE_ID) if case.get("recipe") else None
    state = tools.State(recipe, case.get("step", 0), case.get("scale", 1.0), case.get("timers", []), [])
    started, first, text, actions = time.time(), None, "", []
    for event in agent.reply(ctx, state, [], case["q"]):
        first = first or time.time() - started
        if event["type"] == "action":
            actions.append(event["action"])
        elif event["type"] == "done":
            text = event["text"]
    return {**case, "text": text, "actions": actions, "first": first or 0, "total": time.time() - started,
            "problems": problems(case, text, actions)}


def describe(action: dict[str, Any]) -> str:
    if action["type"] == "show_results":
        return "show_results: " + ", ".join(r["title"] for r in action["results"])
    return ", ".join(str(v) for v in action.values())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--group")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--out", type=Path, default=REPO / "eval" / "results.md")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads((REPO / "eval" / "questions.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if args.group in (None, c["group"])] * args.repeat
    ctx = get_context()
    ctx.index.search("warm up", None, "keyword", None, 1)
    results = []
    for case in cases:
        result = run(case)
        results.append(result)
        print(("PASS " if not result["problems"] else "FAIL ") + case["q"], *result["problems"], sep="  ")

    passed = sum(not r["problems"] for r in results)
    firsts = sorted(r["first"] for r in results)
    lines = ["# Evaluation results", "",
             f"{date.today()}, model `{ctx.settings.llm_model}`, search mode `{ctx.settings.retrieval_mode}`. "
             f"Written by `eval/run_eval.py`; pass or fail is an automatic check for actions and key words.", "",
             f"**{passed} of {len(results)} passed.** First words or action after {statistics.median(firsts):.1f} s (median), "
             f"{firsts[int(len(firsts) * 0.9)]:.1f} s (90th percentile), measured from the development laptop.", "",
             "| Group | Passed |", "|---|---|"]
    for group in dict.fromkeys(r["group"] for r in results):
        rows = [r for r in results if r["group"] == group]
        lines.append(f"| {group} | {sum(not r['problems'] for r in rows)} of {len(rows)} |")
    for r in results:
        lines += ["", f"### {'✅' if not r['problems'] else '❌'} {r['q']}", ""]
        lines += [f"- **Problem:** {p}" for p in r["problems"]]
        lines += [f"- Action: {describe(a)}" for a in r["actions"]]
        lines += [f"- Reply ({r['total']:.1f} s): {' '.join(r['text'].split())}"]
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{passed}/{len(results)} passed. Report: {args.out}")


if __name__ == "__main__":
    main()
