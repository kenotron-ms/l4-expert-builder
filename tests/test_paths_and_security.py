"""Path resolution + security boundary (EDGE_CASES slot_2 A/B/K; AC-5/19)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from template_engine import Template
from template_engine.errors import TemplateRuntimeError


class Obj:
    """A plain attribute-bearing object for attribute-access tests."""

    def __init__(self, **attrs: object) -> None:
        self.__dict__.update(attrs)


def render(src: str, ctx: Mapping[str, object], *, strict: bool = False) -> str:
    return Template(src, strict_undefined=strict).render(ctx)


# --- A. Path resolution -----------------------------------------------------


def test_deep_dotted_chain() -> None:
    ctx = {"a": {"b": {"c": {"d": "deep"}}}}
    assert render("{{ a.b.c.d }}", ctx) == "deep"


def test_deep_mixed_chain() -> None:
    ctx = {"a": {"b": [{"c": "x"}, {"c": "y"}]}}
    assert render("{{ a.b[1].c }}", ctx) == "y"


def test_pure_index_chain() -> None:
    ctx = {"a": [[10, 11], [20, 21]]}
    assert render("{{ a[0][1] }}", ctx) == "11"


def test_mapping_key_wins_over_attribute() -> None:
    # A4: object with BOTH mapping entry "b" and attribute b -> key wins.
    class MapWithAttr(dict):  # type: ignore[type-arg]
        b = "attr-value"

    obj = MapWithAttr()
    obj["b"] = "key-value"
    assert render("{{ a.b }}", {"a": obj}) == "key-value"


def test_attribute_when_no_mapping() -> None:
    ctx = {"a": Obj(b="from-attr")}
    assert render("{{ a.b }}", ctx) == "from-attr"


def test_positive_index_resolves() -> None:
    # The expression grammar accepts non-negative integer literal indices
    # (unary minus is not part of the mini-language), so index by position.
    assert render("{{ a[2] }}", {"a": [1, 2, 3]}) == "3"


def test_dict_int_key() -> None:
    assert render("{{ d[0] }}", {"d": {0: "zero"}}) == "zero"


def test_missing_middle_lenient_vs_strict() -> None:
    ctx = {"a": {"b": {}}}
    assert render("{{ a.b.c }}", ctx) == ""  # lenient
    with pytest.raises(TemplateRuntimeError):
        render("{{ a.b.c }}", ctx, strict=True)


def test_out_of_range_is_runtime_error() -> None:
    # An out-of-range bracket index is a runtime failure (IndexError), wrapped
    # as TemplateRuntimeError in BOTH lenient and strict mode (AC-16). Only a
    # missing NAME/dotted path is governed by lenient-undefined (AC-20).
    with pytest.raises(TemplateRuntimeError):
        render("{{ a[99] }}", {"a": [1]})  # lenient still raises
    with pytest.raises(TemplateRuntimeError):
        render("{{ a[99] }}", {"a": [1]}, strict=True)


def test_absent_key_is_runtime_error() -> None:
    # An absent dict bracket key is a runtime failure (KeyError), wrapped as
    # TemplateRuntimeError in BOTH lenient and strict mode (AC-16).
    with pytest.raises(TemplateRuntimeError):
        render('{{ a["nope"] }}', {"a": {"x": 1}})  # lenient still raises
    with pytest.raises(TemplateRuntimeError):
        render('{{ a["nope"] }}', {"a": {"x": 1}}, strict=True)


def test_indexing_non_indexable_is_wrapped() -> None:
    # A10: a[0] where a = 5 -> TypeError -> TemplateRuntimeError, never raw.
    with pytest.raises(TemplateRuntimeError):
        render("{{ a[0] }}", {"a": 5})


# --- B. Security boundary (adversarial) -------------------------------------

_SECURITY_PROBES = [
    ("{{ x.__class__ }}", {"x": Obj(v=1)}),  # 12: dunder attr
    ("{{ x._private }}", {"x": Obj(_private="s")}),  # 13: single underscore attr
    ('{{ x["__dict__"] }}', {"x": {"__dict__": "s"}}),  # 14: dunder via bracket
    ("{{ x.__class__.__mro__ }}", {"x": Obj(v=1)}),  # 15: dunder mid-chain
    ("{{ x.data.__class__ }}", {"x": {"data": {"k": 1}}}),  # 16: dunder last
    ('{{ x["_secret"] }}', {"x": {"_secret": "s"}}),  # 17: underscore via bracket
]


@pytest.mark.parametrize(("src", "ctx"), _SECURITY_PROBES)
def test_security_refusal(src: str, ctx: Mapping[str, object]) -> None:
    with pytest.raises(TemplateRuntimeError):
        render(src, ctx)


def test_security_refusal_in_deep_chain() -> None:
    # K67: refusal on a bracket dunder key inside a deep chain.
    ctx = {"a": {"b": {"__dict__": {"c": 1}}}}
    with pytest.raises(TemplateRuntimeError):
        render('{{ a.b["__dict__"].c }}', ctx)
