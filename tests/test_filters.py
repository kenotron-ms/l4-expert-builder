"""Filters: default truth table, chaining, unknown/raising, shadowing (AC-9/10)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from template_engine import Environment, Template
from template_engine.errors import TemplateRuntimeError
from template_engine.runtime import BUILTIN_FILTERS


def render(src: str, ctx: Mapping[str, object] | None = None) -> str:
    return Template(src).render(ctx or {})


# --- C. default truth table (C19-26) ----------------------------------------


def test_default_on_undefined() -> None:
    assert render('{{ missing | default("n/a") }}', {}) == "n/a"


def test_default_on_none() -> None:
    assert render('{{ v | default("n/a") }}', {"v": None}) == "n/a"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0, "0"),  # C21
        (0.0, "0.0"),  # C22
        ("", ""),  # C23
        ([], "[]"),  # C24
        ({}, "{}"),  # C25
        (False, "False"),  # C26
    ],
)
def test_default_passes_falsy_present_values(value: object, expected: str) -> None:
    # C27: a naive `if not value:` would wrongly substitute here.
    assert render('{{ v | default("n/a") }}', {"v": value}) == expected


# --- D. default chained with other filters (D28-31) -------------------------


def test_default_then_upper_missing() -> None:
    assert render('{{ v | default("n/a") | upper }}', {}) == "N/A"


def test_default_then_upper_none() -> None:
    assert render('{{ v | default("n/a") | upper }}', {"v": None}) == "N/A"


def test_default_then_upper_present() -> None:
    assert render('{{ v | default("n/a") | upper }}', {"v": "hi"}) == "HI"


def test_default_then_upper_zero() -> None:
    assert render('{{ v | default("n/a") | upper }}', {"v": 0}) == "0"


# --- F. filters -------------------------------------------------------------


def test_unknown_filter_names_it() -> None:
    with pytest.raises(TemplateRuntimeError) as excinfo:
        render("{{ v | bogus }}", {"v": "x"})
    assert "bogus" in str(excinfo.value)


def test_filter_that_raises_is_wrapped_and_names_filter() -> None:
    env = Environment()

    def boom(_v: object) -> object:
        return 1 / 0

    env.add_filter("boom", boom)
    tmpl = env.from_string("{{ v | boom }}")
    with pytest.raises(TemplateRuntimeError) as excinfo:
        tmpl.render({"v": 1})
    assert "boom" in str(excinfo.value)


def test_user_filter_shadows_builtin() -> None:
    env = Environment()
    env.add_filter("upper", lambda v: str(v)[::-1])  # reverse instead of upper
    tmpl = env.from_string("{{ v | upper }}")
    assert tmpl.render({"v": "abc"}) == "cba"


def test_user_filter_via_constructor_shadows_builtin() -> None:
    env = Environment(filters={"upper": lambda v: "SHADOWED"})
    assert env.from_string("{{ v | upper }}").render({"v": "x"}) == "SHADOWED"


def test_filters_left_to_right_order() -> None:
    env = Environment()
    env.add_filter("a", lambda v: str(v) + "A")
    env.add_filter("b", lambda v: str(v) + "B")
    assert env.from_string("{{ v | a | b }}").render({"v": "x"}) == "xAB"


def test_builtins_present() -> None:
    for name in ("upper", "lower", "length", "default"):
        assert name in BUILTIN_FILTERS


def test_upper_lower_length() -> None:
    assert render("{{ v | upper }}", {"v": "aB"}) == "AB"
    assert render("{{ v | lower }}", {"v": "aB"}) == "ab"
    assert render("{{ v | length }}", {"v": [1, 2, 3]}) == "3"


def test_length_on_str_list_dict() -> None:
    assert render("{{ v | length }}", {"v": "hello"}) == "5"
    assert render("{{ v | length }}", {"v": {"a": 1, "b": 2}}) == "2"


def test_length_on_int_is_wrapped() -> None:
    # K69: length on an int -> wrapped error.
    with pytest.raises(TemplateRuntimeError):
        render("{{ v | length }}", {"v": 5})


def test_numeric_filter_literal_args() -> None:
    env = Environment()
    env.add_filter("add", lambda v, n: int(v) + n)
    assert env.from_string("{{ v | add(5) }}").render({"v": 10}) == "15"
