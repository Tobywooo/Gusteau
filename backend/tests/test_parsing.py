import pytest

from gusteau import parsing as p


@pytest.mark.parametrize(
    "line, qty, qty_max, unit, item",
    [
        ("300 g flour", 300, None, "g", "flour"),
        ("¼ teaspoon ground nutmeg", 0.25, None, "tsp", "ground nutmeg"),
        ("2¼ cup of water", 2.25, None, "cup", "water"),
        ("1 ⅛ pounds (500 g / 2 ⅛ cups) white granulated sugar", 1.125, None, "lb", "white granulated sugar"),
        ("3–4 tablespoon finely diced onion", 3, 4, "tbsp", "finely diced onion"),
        ("3 medium tomatoes, diced", 3, None, None, "medium tomatoes"),
        ("2 pounds (900 grams) chicken pieces", 2, None, "lb", "chicken pieces"),
        ("Salt", None, None, None, "Salt"),
        ("Oil for deep frying", None, None, None, "Oil for deep frying"),
        ("1.5 l stock", 1.5, None, "l", "stock"),
    ],
)
def test_parse_ingredient(line, qty, qty_max, unit, item):
    out = p.parse_ingredient(line)
    assert (out["qty"], out["qty_max"], out["unit"], out["item"]) == (qty, qty_max, unit, item)
    assert out["raw"] == line


def test_note_is_kept():
    assert p.parse_ingredient("5 ounces lettuce leaves, washed (4 cups)")["note"] == "4 cups; washed"


@pytest.mark.parametrize(
    "step, expected",
    [
        ("Bake for 25 minutes.", [("Bake", 1500)]),
        ("Simmer 20–30 minutes until thick", [("Simmer", 1200)]),
        ("Simmer for 1½ hours", [("Simmer", 5400)]),
        ("Stir every 5 minutes.", []),
        ("Add the onion and stir.", []),
        ("Fry for 30 seconds, then boil for 10 minutes", [("Fry", 30), ("Boil", 600)]),
    ],
)
def test_find_timers(step, expected):
    assert [(t["label"], t["seconds"]) for t in p.find_timers(step)] == expected


@pytest.mark.parametrize(
    "text, minutes",
    [("1 hour 30 minutes", 90), ("Prep: 15 minutesBaking: 20 minutes", 35), ("1–2 hours", 120), ("1 day", 1440),
     (None, None), ("a while", None)],
)
def test_parse_duration(text, minutes):
    assert p.parse_duration(text) == minutes


@pytest.mark.parametrize("text, n", [("4", 4), ("4–6", 4), ("4 servings", 4), ("1 cake", None), ("About 6", 6), (None, None)])
def test_parse_servings(text, n):
    assert p.parse_servings(text) == n


def test_long_steps_split_without_losing_text():
    text = " ".join(f"Sentence number {i} tells the cook something useful." for i in range(14))
    parts = p.split_step(text)
    assert len(parts) > 1 and " ".join(parts) == text and max(map(len, parts)) < 400


def test_techniques_and_links():
    assert p.find_techniques("Sauté the onion, then deglaze with wine and simmer.") == ["saute", "deglaze", "simmer"]
    items = [p.parse_ingredient(x) for x in ("2 yellow onions", "1 cup red wine", "3 tomatoes, diced")]
    assert p.link_ingredients("Cook the onion, then add the tomato.", items) == [0, 2]


def test_allergens():
    items = [p.parse_ingredient(x) for x in ("200 ml coconut milk", "1 cup flour", "2 eggs", "1 tbsp peanut butter")]
    assert p.find_allergens(items) == ["eggs", "wheat / gluten", "peanuts"]


def test_build_recipe_rejects_incomplete_pages():
    with pytest.raises(ValueError, match="ingredients"):
        p.build_recipe([{"text": "Mix it all.", "line_type": "ol", "section": "Procedure"}])


def test_build_recipe_skips_variations():
    lines = [
        {"text": "1 cup milk", "line_type": "ul", "section": "Ingredients"},
        {"text": "2 eggs", "line_type": "ul", "section": "Ingredients"},
        {"text": "Whisk the eggs.", "line_type": "ol", "section": "Procedure"},
        {"text": "Add the milk.", "line_type": "ol", "section": "Procedure"},
        {"text": "Use cream.", "line_type": "ol", "section": "Variation II"},
    ]
    recipe = p.build_recipe(lines)
    assert [s["text"] for s in recipe["steps"]] == ["Whisk the eggs.", "Add the milk."]
    assert recipe["steps"][1]["ingredients"] == [0]


def test_links_prefer_the_full_name():
    items = [p.parse_ingredient(x) for x in ("75 g caster sugar", "100 g brown sugar", "75 g butter")]
    assert p.link_ingredients("Stir in the brown sugar.", items) == [1]
    assert p.link_ingredients("Bake until golden brown.", items) == []
    assert p.link_ingredients("Blend all ingredients until smooth.", items) == [0, 1, 2]


def test_ice_water_bath_is_not_a_bain_marie():
    assert "bain-marie" not in p.find_techniques("Transfer to an ice water bath.")
