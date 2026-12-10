import pytest

from gusteau.errors import ValidationError
from gusteau.units import convert, format_ingredient, format_quantity


@pytest.mark.parametrize("value, unit, text", [(1.5, "cup", "1½"), (0.25, None, "¼"), (2, None, "2"), (0.333, "cup", "⅓"),
                                               (250.4, "g", "250"), (2.999, None, "3"), (33.0, None, "33")])
def test_format_quantity(value, unit, text):
    assert format_quantity(value, unit) == text


def test_scaling():
    assert format_ingredient({"qty": 1.5, "unit": "cup"}, 2) == "3 cups"
    assert format_ingredient({"qty": 1, "qty_max": 2, "unit": "tbsp"}, 0.5) == "½–1 tbsp"
    assert format_ingredient({"qty": None}) == ""


def test_convert():
    assert convert(350, "F", "C")["display"] == "177 °C"
    assert convert(180, "celsius", "fahrenheit")["result"] == 356
    assert convert(1, "cup", "ml")["display"] == "237 ml"
    assert convert(2, "cups", "g", "all-purpose flour") == {"result": 240, "unit": "g", "display": "240 g", "approximate": True}
    assert convert(1, "cup", "grams", "brown sugar")["display"] == "213 g"


def test_convert_refuses_to_guess():
    with pytest.raises(ValidationError):
        convert(1, "cup", "g", "dragon fruit")
    with pytest.raises(ValidationError):
        convert(1, "cup", "f")
    with pytest.raises(ValidationError):
        convert(1, "smidgen", "g")
