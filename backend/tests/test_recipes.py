import pytest

from gusteau import recipes
from gusteau.errors import NotFoundError, ValidationError
from gusteau.search_index import build_filter


def test_scale_changes_amounts_not_the_stored_recipe(recipe):
    scaled = recipes.scale(recipe, servings=6)
    assert [i["amount"] for i in scaled["ingredients"]] == ["6", "3 tbsp", "1.5 l"]
    assert "amount" not in recipe["ingredients"][0]


def test_scale_limits(recipe):
    with pytest.raises(ValidationError):
        recipes.scale(recipe, servings=1000)
    with pytest.raises(ValidationError, match="doesn't say"):
        recipes.scale({**recipe, "servings": None}, servings=4)


def test_filters_are_escaped():
    assert build_filter("x' or 1 eq 1", None, 30) == "cuisine eq 'x'' or 1 eq 1' and total_minutes le 30"
    assert build_filter() is None


@pytest.mark.parametrize("name, slug", [("deglaze", "deglaze"), ("Sauté", "saute"), ("sauteing", "saute"), ("what is braising", "braise")])
def test_find_technique(name, slug):
    assert recipes.find_technique(name)["slug"] == slug


def test_substitutes_prefer_the_longest_match():
    assert recipes.find_substitute("dry white wine")["ingredient"] == "white wine"
    assert recipes.find_substitute("brown sugar")["ingredient"] == "brown sugar"
    assert recipes.find_substitute("unobtainium") is None


def test_store_rejects_bad_ids(ctx):
    with pytest.raises(ValidationError):
        ctx.store.get_recipe("../../secrets")
    with pytest.raises(NotFoundError):
        ctx.store.get_recipe("b" * 32)


def test_cautions(recipe):
    assert recipes.cautions(recipe) == []  # beef stock is not ground beef
    recipe["ingredients"] += [{"raw": r} for r in ("500 g chicken thighs", "2 cups chicken stock")]
    recipe["steps"].append({"text": "Pour into sterilized jars and seal."})
    notes = recipes.cautions(recipe)
    assert len(notes) == 2 and "tested canning recipe" in notes[0] and "165°F" in notes[1]
    assert recipes.cautions({**recipe, "ingredients": [{"raw": "2 cups chicken stock"}], "steps": []}) == []
