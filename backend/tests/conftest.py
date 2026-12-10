import types

import pytest

from gusteau import parsing
from gusteau.context import Context
from gusteau.local_store import LocalStore

RECIPE_ID = "a" * 32


class FakeIndex:
    def __init__(self):
        self.calls = []
        self.rows = [{"id": RECIPE_ID, "title": "Onion Soup", "summary": "Soup.", "cuisine": "French", "course": "Soup",
                      "total_minutes": 60, "servings": 4, "step_count": 3, "image_url": ""}]

    def search(self, query, vector, mode, odata_filter, top, skip=0):
        self.calls.append((query, mode, odata_filter))
        return [] if odata_filter and "Martian" in odata_filter else self.rows[:top]


@pytest.fixture
def recipe():
    lines = [{"text": t, "line_type": "ul", "section": "Ingredients"} for t in ("4 onions, sliced", "2 tbsp butter", "1 l beef stock")]
    lines += [{"text": t, "line_type": "ol", "section": "Procedure"} for t in (
        "Melt the butter and sweat the onions for 30 minutes.", "Add the stock and simmer.", "Serve.")]
    return {"id": RECIPE_ID, "title": "Onion Soup", "cuisine": "French", "servings": 4, "total_minutes": 60,
            "source_url": "https://example.org", "author": "A", "licence": "CC BY-SA 4.0", **parsing.build_recipe(lines)}


@pytest.fixture
def ctx(tmp_path, recipe):
    settings = types.SimpleNamespace(recipes_container="recipes", raw_container="raw", retrieval_mode="keyword", chat_history_turns=6)
    store = LocalStore(settings, tmp_path)
    store.ensure_resources()
    store.save_recipe(recipe, {"raw": True})
    return Context(settings, store, FakeIndex())
