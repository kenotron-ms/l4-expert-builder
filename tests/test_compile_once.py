"""Compile-once / render-many + state isolation (AC-13).

Construction parses (syntax errors surface then), render walks the stored AST
with no state leak, and ``get_template`` compiles a name at most once.
"""

from __future__ import annotations

import pytest
from template_engine import Environment, Template
from template_engine.ast_nodes import TemplateNode
from template_engine.errors import TemplateSyntaxError


def test_construction_parses_and_stores_ast() -> None:
    tmpl = Template("Hi {{ name }}")
    assert isinstance(tmpl.node, TemplateNode)
    assert tmpl.source == "Hi {{ name }}"


def test_syntax_error_at_construction_not_render() -> None:
    with pytest.raises(TemplateSyntaxError):
        Template("{% if x %}oops")  # unclosed -> raises at construction


def test_render_many_is_isolated() -> None:
    # J64: same compiled Template, divergent contexts -> no leak between renders.
    tmpl = Template("{% for x in xs %}{{ x }}{% endfor %}:{{ y }}")
    first = tmpl.render({"xs": [1, 2], "y": "A"})
    second = tmpl.render({"xs": [3], "y": "B"})
    assert first == "12:A"
    assert second == "3:B"
    # Rendering again with the original context reproduces the original output.
    assert tmpl.render({"xs": [1, 2], "y": "A"}) == "12:A"


def test_render_does_not_mutate_context() -> None:
    tmpl = Template("{% for x in xs %}{{ x }}{% endfor %}")
    ctx = {"xs": [1, 2, 3]}
    tmpl.render(ctx)
    assert ctx == {"xs": [1, 2, 3]}  # untouched


def test_get_template_compiles_once() -> None:
    calls: list[str] = []

    def loader(name: str) -> str:
        calls.append(name)
        return "X"

    env = Environment(loader=loader)
    first = env.get_template("t")
    second = env.get_template("t")
    assert first is second  # cached instance
    assert calls == ["t"]  # loader hit exactly once


def test_none_context_defaults_to_empty() -> None:
    assert Template("{{ x | default('d') }}".replace("'", '"')).render() == "d"
