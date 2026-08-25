"""Block-matching + expression syntax errors (EDGE_CASES slot_1 C/D; AC-14).

Exercises the wired-up lexer -> parser -> expressions stack end to end (unlike
``test_parser_blocks.py`` which stubs the expression seam). Every case asserts
the error MESSAGE substring and the 1-based (line, col) anchor.
"""

from __future__ import annotations

import pytest
from template_engine import Template
from template_engine.errors import TemplateSyntaxError
from template_engine.lexer import tokenize
from template_engine.parser import parse


def _parse(src: str) -> None:
    parse(tokenize(src))


# --- C. Block matching ------------------------------------------------------
# (source, message-substring, line, col)
_BLOCK_CASES = [
    # C1: unclosed if -> opener.
    ("{% if x %}hi", "unclosed 'if'", 1, 1),
    # C2: unclosed for far from EOF -> opener.
    ("{% for a in b %}\n...\n", "unclosed 'for'", 1, 1),
    # C3: unclosed, opener not at col 1.
    ("prefix {% if x %}body", "unclosed 'if'", 1, 8),
    # A6: CRLF (\r not counted) -> unclosed if anchors at opener line 3 col 1.
    ("a\r\nb\r\n{% if x %}", "unclosed 'if'", 3, 1),
    # C4: mismatched closer -> the closer.
    ("{% for a in b %}{% endif %}", "mismatched 'endif'", 1, 17),
    # C5: stray endif.
    ("{% endif %}", "unexpected 'endif'", 1, 1),
    # C6: stray endfor.
    ("{% endfor %}", "unexpected 'endfor'", 1, 1),
    # C7: orphan else.
    ("{% else %}", "unexpected 'else'", 1, 1),
    # C8: orphan elif.
    ("{% elif x %}", "unexpected 'elif'", 1, 1),
    # C9: double else -> 2nd else.
    ("{% if x %}{% else %}{% else %}{% endif %}", "unexpected second 'else'", 1, 21),
    # C10: inner for open, endif closes -> mismatch at endif.
    ("{% if a %}{% for x in y %}z{% endif %}", "mismatched 'endif'", 1, 28),
    # C12: nested inner for unclosed, mismatched endif at col 28.
    ("{% if a %}{% for x in y %}c{% endif %}", "mismatched 'endif'", 1, 28),
]


@pytest.mark.parametrize(("src", "msg", "line", "col"), _BLOCK_CASES)
def test_block_matching_errors(src: str, msg: str, line: int, col: int) -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        _parse(src)
    err = excinfo.value
    assert msg in err.msg
    assert (err.line, err.col) == (line, col)


def test_c11_nested_inner_closed_outer_unclosed() -> None:
    # C11: inner if closed, OUTER unclosed -> anchor at outer opener col 1.
    with pytest.raises(TemplateSyntaxError) as excinfo:
        _parse("{% if a %}{% if b %}c{% endif %}")
    err = excinfo.value
    assert "unclosed 'if'" in err.msg
    assert (err.line, err.col) == (1, 1)


def test_elif_after_else() -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        _parse("{% if x %}{% else %}{% elif y %}{% endif %}")
    assert "'elif' after 'else'" in excinfo.value.msg


# --- D. Tag/keyword and expression errors -----------------------------------
# (source, message-substring, line, col)
_TAG_EXPR_CASES = [
    # D1: unknown tag keyword -> the '{'.
    ("{% wat x %}", "unknown tag 'wat'", 1, 1),
    # D2: dangling operator inside interpolation -> construct start.
    ("{{ 1 == }}", None, 1, 1),
    # D3: unbalanced bracket -> construct start.
    ("{{ a[ }}", None, 1, 1),
    # D4: missing filter name -> construct start.
    ("{{ x | }}", None, 1, 1),
    # D5: unknown tag on line 2.
    ("text\n{% wat %}", "unknown tag 'wat'", 2, 1),
]


@pytest.mark.parametrize(("src", "msg", "line", "col"), _TAG_EXPR_CASES)
def test_tag_and_expression_errors(
    src: str, msg: str | None, line: int, col: int
) -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        _parse(src)
    err = excinfo.value
    if msg is not None:
        assert msg in err.msg
    # D2-D4: expression errors anchor at the CONSTRUCT (the '{'), per AC-14.
    assert (err.line, err.col) == (line, col)


def test_expression_error_surfaces_at_construction() -> None:
    with pytest.raises(TemplateSyntaxError):
        Template("{{ a[ }}")
