"""Unit tests for the block/statement parser (task 03).

These tests exercise the parser's OWN responsibilities: block matching, the
if/for state machine, error anchors (line/col), and node position metadata. The
expression sub-parser (task 04) is stubbed here via monkeypatching the three
delegation seams on :mod:`template_engine.parser` so this task is verifiable in
isolation; task 08's suite re-tests the wired-up expression behaviour end to end.
"""

from __future__ import annotations

import pytest
from template_engine import parser as parser_mod
from template_engine.ast_nodes import (
    ForNode,
    IfNode,
    IncludeNode,
    InterpNode,
    TemplateNode,
    TextNode,
)
from template_engine.errors import TemplateSyntaxError
from template_engine.lexer import tokenize
from template_engine.parser import parse


@pytest.fixture(autouse=True)
def _stub_expressions(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the task-04 expression seams with trivial, inspectable stand-ins.

    - ``_parse_expression`` returns the raw text (a str) as the ``Expr`` slot.
    - ``_parse_for_target`` splits ``'<var> in <expr>'`` naively.
    - ``_parse_include_name`` strips surrounding double-quotes from the payload.
    """

    def fake_expr(text: str, line: int, col: int) -> object:
        return ("expr", text)

    def fake_for(text: str, line: int, col: int) -> tuple[str, object]:
        var, _, it = text.partition(" in ")
        return var.strip(), ("expr", it.strip())

    def fake_include(text: str, line: int, col: int) -> str:
        return text.strip().strip('"')

    monkeypatch.setattr(parser_mod, "_parse_expression", fake_expr)
    monkeypatch.setattr(parser_mod, "_parse_for_target", fake_for)
    monkeypatch.setattr(parser_mod, "_parse_include_name", fake_include)


# --- Well-formed trees -----------------------------------------------------


def test_if_elif_else_three_branches() -> None:
    tree = parse(tokenize("{% if x %}a{% elif y %}b{% else %}c{% endif %}"))
    assert isinstance(tree, TemplateNode)
    assert len(tree.body) == 1
    node = tree.body[0]
    assert isinstance(node, IfNode)
    assert len(node.branches) == 3
    conds = [b[0] for b in node.branches]
    assert conds[0] == ("expr", "x")
    assert conds[1] == ("expr", "y")
    assert conds[2] is None  # else has cond None
    # Each branch body is a single TextNode.
    for _, body in node.branches:
        assert len(body) == 1
        assert isinstance(body[0], TextNode)
    assert [b[1][0].text for b in node.branches] == ["a", "b", "c"]


def test_for_with_interp_body() -> None:
    tree = parse(tokenize("{% for i in xs %}{{ i }}{% endfor %}"))
    assert len(tree.body) == 1
    node = tree.body[0]
    assert isinstance(node, ForNode)
    assert node.var == "i"
    assert node.iterable == ("expr", "xs")
    assert len(node.body) == 1
    assert isinstance(node.body[0], InterpNode)
    assert node.body[0].expr == ("expr", "i")


def test_include_node() -> None:
    tree = parse(tokenize('{% include "partial.html" %}'))
    assert len(tree.body) == 1
    node = tree.body[0]
    assert isinstance(node, IncludeNode)
    assert node.name == "partial.html"


def test_nested_if_inside_for() -> None:
    tree = parse(tokenize("{% for i in xs %}{% if i %}x{% endif %}{% endfor %}"))
    outer = tree.body[0]
    assert isinstance(outer, ForNode)
    inner = outer.body[0]
    assert isinstance(inner, IfNode)
    assert len(inner.branches) == 1


# --- Node position metadata (AC-17) ---------------------------------------


def test_nodes_carry_opener_positions() -> None:
    tree = parse(tokenize("hi{% if x %}a{% endif %}"))
    text, iff = tree.body
    assert isinstance(text, TextNode)
    assert (text.line, text.col) == (1, 1)
    assert isinstance(iff, IfNode)
    # opener '{% if x %}' starts at offset 2 -> col 3
    assert (iff.line, iff.col) == (1, 3)


# --- Error anchors (EDGE_CASES slot_1 C-table) ----------------------------


def _err(src: str) -> TemplateSyntaxError:
    with pytest.raises(TemplateSyntaxError) as exc:
        parse(tokenize(src))
    return exc.value


def test_unclosed_if_at_start() -> None:
    e = _err("{% if x %}hi")
    assert (e.line, e.col) == (1, 1)


def test_unclosed_if_after_prefix() -> None:
    e = _err("prefix {% if x %}body")
    assert (e.line, e.col) == (1, 8)


def test_mismatched_closer_anchors_at_closer() -> None:
    e = _err("{% for a in b %}{% endif %}")
    assert (e.line, e.col) == (1, 17)


def test_unexpected_orphan_closer() -> None:
    e = _err("{% endif %}")
    assert (e.line, e.col) == (1, 1)


def test_double_else() -> None:
    e = _err("{% if a %}{% else %}{% else %}{% endif %}")
    assert (e.line, e.col) == (1, 21)


def test_nested_outer_unclosed_anchors_outer() -> None:
    e = _err("{% if a %}{% if b %}c{% endif %}")
    assert (e.line, e.col) == (1, 1)


def test_unknown_tag() -> None:
    e = _err("{% wat x %}")
    assert (e.line, e.col) == (1, 1)


# --- Extra state-machine coverage -----------------------------------------


def test_elif_after_else_rejected() -> None:
    e = _err("{% if a %}{% else %}{% elif b %}{% endif %}")
    # anchor at the offending elif token
    assert (e.line, e.col) == (1, 21)


def test_endfor_mismatched_on_if() -> None:
    e = _err("{% if a %}{% endfor %}")
    assert (e.line, e.col) == (1, 11)


def test_orphan_else() -> None:
    e = _err("{% else %}{% endif %}")
    assert (e.line, e.col) == (1, 1)


def test_empty_template_is_empty_body() -> None:
    tree = parse(tokenize(""))
    assert isinstance(tree, TemplateNode)
    assert tree.body == []
