"""Loops: loop vars, nested shadow/restore, edge iterables (EDGE_CASES slot_2 H; AC-7)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping

import pytest
from template_engine import Template
from template_engine.errors import TemplateRuntimeError


def render(
    src: str, ctx: Mapping[str, object] | None = None, *, strict: bool = False
) -> str:
    return Template(src, strict_undefined=strict).render(ctx or {})


def test_basic_iteration() -> None:
    assert render("{% for x in xs %}{{ x }}{% endfor %}", {"xs": [1, 2, 3]}) == "123"


def test_empty_iterable_renders_nothing() -> None:
    assert render("[{% for x in xs %}{{ x }}{% endfor %}]", {"xs": []}) == "[]"


def test_single_element_loop_vars() -> None:
    src = "{% for x in xs %}{{ loop.index }}{{ loop.first }}{{ loop.last }}{{ loop.length }}{% endfor %}"
    assert render(src, {"xs": ["a"]}) == "1TrueTrue1"


def test_loop_var_values() -> None:
    src = (
        "{% for x in xs %}"
        "[{{ loop.index }},{{ loop.index0 }},{{ loop.first }},{{ loop.last }},{{ loop.length }}]"
        "{% endfor %}"
    )
    out = render(src, {"xs": ["a", "b", "c"]})
    assert out == "[1,0,True,False,3][2,1,False,False,3][3,2,False,True,3]"


def test_generator_is_materialized() -> None:
    # H52: a one-shot generator must be materialized so length/last work.
    def gen() -> Iterator[int]:
        yield from (7, 8, 9)

    src = "{% for x in xs %}{{ x }}:{{ loop.last }};{% endfor %}"
    assert render(src, {"xs": gen()}) == "7:False;8:False;9:True;"


def test_non_iterable_raises() -> None:
    # H53.
    with pytest.raises(TemplateRuntimeError):
        render("{% for i in n %}{{ i }}{% endfor %}", {"n": 5})


def test_string_iterates_by_character() -> None:
    assert render("{% for c in s %}{{ c }}-{% endfor %}", {"s": "ab"}) == "a-b-"


def test_nested_loops_shadow_and_restore() -> None:
    # H54: inner loop shadows outer loop/var; outer restored after endfor.
    src = (
        "{% for x in xs %}"
        "{% for y in ys %}{{ x }}{{ y }}{% endfor %}"
        "|{{ x }}:{{ loop.index }}|"
        "{% endfor %}"
    )
    out = render(src, {"xs": ["A", "B"], "ys": ["1", "2"]})
    # After the inner endfor the outer x and outer loop.index are restored.
    assert out == "A1A2|A:1|B1B2|B:2|"


def test_missing_iterable_lenient_vs_strict() -> None:
    # H56: parity with the undefined switch.
    assert render("{% for x in xs %}{{ x }}{% endfor %}", {}) == ""
    with pytest.raises(TemplateRuntimeError):
        render("{% for x in xs %}{{ x }}{% endfor %}", {}, strict=True)


def test_context_not_mutated_by_loop() -> None:
    ctx = {"xs": [1, 2], "x": "outer"}
    render("{% for x in xs %}{{ x }}{% endfor %}", ctx)
    assert ctx["x"] == "outer"  # loop binding did not leak into caller's dict
    assert "loop" not in ctx
