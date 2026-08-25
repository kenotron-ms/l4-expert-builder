"""Conditionals: comparisons, and/or/not precedence, elif/else, literals (AC-6)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from template_engine import Template


def render(src: str, ctx: Mapping[str, object] | None = None) -> str:
    return Template(src).render(ctx or {})


@pytest.mark.parametrize(
    ("src", "ctx", "expected"),
    [
        ("{% if a == 1 %}Y{% endif %}", {"a": 1}, "Y"),
        ("{% if a == 1 %}Y{% endif %}", {"a": 2}, ""),
        ("{% if a != 1 %}Y{% endif %}", {"a": 2}, "Y"),
        ("{% if a < 3 %}Y{% endif %}", {"a": 2}, "Y"),
        ("{% if a <= 2 %}Y{% endif %}", {"a": 2}, "Y"),
        ("{% if a > 1 %}Y{% endif %}", {"a": 2}, "Y"),
        ("{% if a >= 2 %}Y{% endif %}", {"a": 2}, "Y"),
    ],
)
def test_comparisons(src: str, ctx: Mapping[str, object], expected: str) -> None:
    assert render(src, ctx) == expected


def test_string_comparison() -> None:
    assert render('{% if s == "hi" %}Y{% endif %}', {"s": "hi"}) == "Y"


def test_if_elif_else_chain() -> None:
    tmpl = Template("{% if a == 1 %}one{% elif a == 2 %}two{% else %}other{% endif %}")
    assert tmpl.render({"a": 1}) == "one"
    assert tmpl.render({"a": 2}) == "two"
    assert tmpl.render({"a": 9}) == "other"


def test_boolean_precedence_not_and_or() -> None:
    # AC-6: "not a and b or c" == Or(And(Not(a), b), c).
    src = "{% if not a and b or c %}Y{% else %}N{% endif %}"
    # not a and b -> False (a truthy); or c -> depends on c.
    assert render(src, {"a": True, "b": True, "c": False}) == "N"
    assert render(src, {"a": True, "b": True, "c": True}) == "Y"
    # not a -> True, and b -> True -> whole thing True.
    assert render(src, {"a": False, "b": True, "c": False}) == "Y"
    # not a -> True, and b False -> False; or c False -> N.
    assert render(src, {"a": False, "b": False, "c": False}) == "N"


def test_not_negation() -> None:
    assert render("{% if not a %}Y{% else %}N{% endif %}", {"a": False}) == "Y"
    assert render("{% if not a %}Y{% else %}N{% endif %}", {"a": True}) == "N"


def test_literal_conditions() -> None:
    assert render("{% if true %}Y{% endif %}") == "Y"
    assert render("{% if false %}Y{% else %}N{% endif %}") == "N"
    assert render("{% if none %}Y{% else %}N{% endif %}") == "N"


def test_truthiness_of_values() -> None:
    assert render("{% if a %}Y{% else %}N{% endif %}", {"a": [1]}) == "Y"
    assert render("{% if a %}Y{% else %}N{% endif %}", {"a": []}) == "N"
    assert render("{% if a %}Y{% else %}N{% endif %}", {"a": 0}) == "N"
    assert render("{% if a %}Y{% else %}N{% endif %}", {"a": "x"}) == "Y"


def test_nested_if() -> None:
    src = "{% if a %}{% if b %}AB{% else %}A{% endif %}{% endif %}"
    assert render(src, {"a": True, "b": True}) == "AB"
    assert render(src, {"a": True, "b": False}) == "A"
    assert render(src, {"a": False, "b": True}) == ""
