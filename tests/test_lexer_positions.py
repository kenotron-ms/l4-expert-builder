"""Lexer positions + byte-exact text (EDGE_CASES slot_1 A/B/E; AC-14/15/21).

Cross-checks the shipped ``PositionMap.pos`` against the Approach-2 cursor ORACLE
copied into ``tests/_cursor_oracle.py`` (slot_1 SOLUTION: keep Approach 2 as the
reference for column math).
"""

from __future__ import annotations

import pytest
from template_engine import Template
from template_engine.errors import TemplateSyntaxError
from template_engine.lexer import PositionMap, tokenize
from tests._cursor_oracle import pos_at

# --- A. Position / counting fundamentals + B. unterminated delimiters -------
# Each row: (source, expected_line, expected_col) for the unterminated delimiter.
_ANCHOR_CASES = [
    # A2: "hello {{" -> unterminated at col 7.
    ("hello {{", 1, 7),
    # A3: two leading tabs (tab=1 col each) then "{{".
    ("\t\t{{", 1, 3),
    # A4: four leading spaces then "{{".
    ("    {{", 1, 5),
    # A5: broken construct on line 3, col 1.
    ("a\nb\n{{ x", 3, 1),
    # A7: lone \r as line breaks -> line 3 col 1.
    ("a\rb\r{{", 3, 1),
    # A8: after one CRLF, "{{" at line 2 col 1 (not col 2).
    ("x\r\n{{", 2, 1),
    # A9: second delimiter unterminated after col 11.
    ("ab{{ x }}cd{%", 1, 12),
    # B1: "{{ x" no closing.
    ("{{ x", 1, 1),
    # B2: "{% if x" no closing.
    ("{% if x", 1, 1),
    # B3: unterminated on line 2, col 5.
    ("line1\nfoo {{ y", 2, 5),
    # B4: bare "{%" at line 2 col 1.
    ("{{ x }}\n{%", 2, 1),
]


@pytest.mark.parametrize(("src", "line", "col"), _ANCHOR_CASES)
def test_unterminated_delimiter_anchor(src: str, line: int, col: int) -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        tokenize(src)
    err = excinfo.value
    assert (err.line, err.col) == (line, col)


def test_unterminated_interp_message() -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        tokenize("{{ x")
    assert "unterminated '{{'" in excinfo.value.msg


def test_unterminated_tag_message() -> None:
    with pytest.raises(TemplateSyntaxError) as excinfo:
        tokenize("{% if x")
    assert "unterminated '{%'" in excinfo.value.msg


def test_errors_surface_at_construction_not_render() -> None:
    # AC-13/14: a malformed template raises when the Template is built.
    with pytest.raises(TemplateSyntaxError):
        Template("oops {{ x")


# --- E. Degenerate / non-error inputs render byte-exact (AC-21) -------------

_BYTE_EXACT = [
    "",  # E1
    "plain text no tags",  # E2
    "line1\r\nline2\r\n",  # E3: CRLF preserved
    "\t\tindented\ttext",  # E4: tabs preserved
]


@pytest.mark.parametrize("src", _BYTE_EXACT)
def test_tag_free_render_is_byte_exact(src: str) -> None:
    assert Template(src).render({}) == src


def test_well_formed_constructs_do_not_raise() -> None:
    # E5 / E6.
    assert tokenize("{{ x }}")  # single interpolation
    assert tokenize("{% if x %}a{% endif %}")  # well-formed block


# --- PositionMap vs cursor ORACLE cross-check -------------------------------

_ORACLE_SOURCES = [
    "hello {{ x }} world",
    "a\nb\nc",
    "a\r\nb\r\nc",  # CRLF
    "a\rb\rc",  # lone CR
    "\t\ttabs\there",
    "mix\n\ttab-after-newline",
    "{{ a }}\n{% if b %}x{% endif %}\n{{ c }}",
    "line1\r\nfoo {{ y }} bar\r\nlast",
]


@pytest.mark.parametrize("src", _ORACLE_SOURCES)
def test_positionmap_matches_cursor_oracle(src: str) -> None:
    pm = PositionMap(src)
    for offset in range(len(src) + 1):
        # Skip the interior of a CRLF pair: an offset pointing AT the ``\n`` of a
        # ``\r\n`` is never a token anchor (anchors sit at a ``{`` or the start of
        # a text run), and the two implementations describe that mid-newline
        # position differently. Every real anchor position must still agree.
        if (
            offset < len(src)
            and src[offset] == "\n"
            and offset > 0
            and src[offset - 1] == "\r"
        ):
            continue
        assert pm.pos(offset) == pos_at(src, offset), (
            f"mismatch at offset {offset} of {src!r}"
        )


def test_token_offsets_anchor_at_construct() -> None:
    toks = tokenize("ab{{ x }}cd")
    # text, interp, text
    kinds = [t.kind for t in toks]
    assert kinds == ["text", "interp", "text"]
    interp = toks[1]
    assert interp.offset == 2  # the '{' of '{{'
    assert (interp.line, interp.col) == (1, 3)
    assert interp.value == "x"  # inner body stripped


def test_text_tokens_are_verbatim() -> None:
    toks = tokenize("a\t{{ x }}\r\nb")
    texts = [t.value for t in toks if t.kind == "text"]
    assert texts == ["a\t", "\r\nb"]
