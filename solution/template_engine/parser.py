"""Stack-based block/statement parser.

Consumes the flat ``list[Token]`` produced by :func:`template_engine.lexer.tokenize`
and produces a nested :class:`TemplateNode` tree. This module owns block MATCHING
(the open/close stack that yields AC-14's mismatched / stray / unclosed errors) and
carries each token's ``(line, col)`` onto the AST nodes (AC-17).

It does NOT parse expression internals: the bodies of ``{{ ... }}`` and of
``if``/``elif``/``for``/``include`` tags are handed to the expression parser
(:mod:`expressions`, task 04), which raises ``TemplateSyntaxError`` anchored at the
construct's ``{`` using the ``(line, col)`` this module passes in.

Anchor rules (from slot_1 SOLUTION, C1-C12):

- Unclosed block at EOF -> anchor at the OPENER token still on the stack.
- Mismatched closer (wrong ``end*`` for the current opener) -> anchor at the CLOSER.
- Stray/orphan closer or misplaced ``else``/``elif`` (empty/wrong stack) -> anchor at
  the offending token.
- Second ``else`` / ``elif``-after-``else`` -> anchor at that middle/closer token.
- Unknown tag keyword -> anchor at the tag token.

The parser never re-invokes the lexer; it consumes the token list only.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ast_nodes import (
    ForNode,
    IfNode,
    IncludeNode,
    InterpNode,
    Node,
    TemplateNode,
    TextNode,
)
from .errors import TemplateSyntaxError
from .expressions import Expr
from .lexer import Token


def _parse_expression(text: str, line: int, col: int) -> Expr:
    """Delegate to the expression parser (task 04), imported lazily.

    The import is deferred so this module loads before ``expressions`` exists and
    so tests can substitute a lightweight expression parser via monkeypatching
    (``template_engine.parser._parse_expression``). Any malformed expression is
    raised by the delegate as ``TemplateSyntaxError`` anchored at ``(line, col)``.
    """

    from .expressions import parse_expression

    return parse_expression(text, line, col)


def _parse_for_target(text: str, line: int, col: int) -> tuple[str, Expr]:
    """Delegate to the expression parser's ``for``-target splitter (task 04)."""

    from .expressions import parse_for_target

    return parse_for_target(text, line, col)


def _parse_include_name(text: str, line: int, col: int) -> str:
    """Delegate to the expression parser's include-name reader (task 04)."""

    from .expressions import parse_include_name

    return parse_include_name(text, line, col)


@dataclass
class _IfFrame:
    """Open-block frame for an if/elif/else chain being assembled."""

    opener: Token
    # Completed (cond, body) branches. ``cond is None`` marks the else branch.
    branches: list[tuple[Expr | None, list[Node]]] = field(default_factory=list)
    # Whether an ``else`` branch has been opened (no elif/else may follow).
    seen_else: bool = False


@dataclass
class _ForFrame:
    """Open-block frame for a for loop being assembled."""

    opener: Token
    var: str
    iterable: Expr
    body: list[Node] = field(default_factory=list)


_Frame = _IfFrame | _ForFrame


def _first_keyword(body: str) -> str:
    """Return the leading keyword of a tag body (``""`` if the body is empty)."""

    parts = body.split(None, 1)
    return parts[0] if parts else ""


def parse(tokens: list[Token]) -> TemplateNode:
    """Parse a token stream into a :class:`TemplateNode`.

    Raises :class:`TemplateSyntaxError` (anchored per the module docstring) on any
    structural or expression-level error.
    """

    # ``stack`` holds open block frames. ``bodies`` is a parallel stack of the body
    # list currently being appended to; ``bodies[0]`` is the template root body.
    root: list[Node] = []
    stack: list[_Frame] = []
    bodies: list[list[Node]] = [root]

    def current_body() -> list[Node]:
        return bodies[-1]

    for tok in tokens:
        if tok.kind == "text":
            current_body().append(TextNode(tok.value, tok.line, tok.col))
            continue

        if tok.kind == "interp":
            expr = _parse_expression(tok.value, tok.line, tok.col)
            current_body().append(InterpNode(expr, tok.line, tok.col))
            continue

        # tok.kind == "tag"
        keyword = _first_keyword(tok.value)
        rest = tok.value[len(keyword) :].strip()

        if keyword == "if":
            expr = _parse_expression(rest, tok.line, tok.col)
            frame = _IfFrame(opener=tok)
            stack.append(frame)
            new_body: list[Node] = []
            frame.branches.append((expr, new_body))
            bodies.append(new_body)

        elif keyword == "elif":
            frame = _require_if_frame(stack, tok, "elif")
            if frame.seen_else:
                raise TemplateSyntaxError("unexpected 'elif' after 'else'", tok.line, tok.col)
            expr = _parse_expression(rest, tok.line, tok.col)
            new_body = []
            frame.branches.append((expr, new_body))
            # Swap the top body to the new branch's body.
            bodies[-1] = new_body

        elif keyword == "else":
            frame = _require_if_frame(stack, tok, "else")
            if frame.seen_else:
                raise TemplateSyntaxError("unexpected second 'else'", tok.line, tok.col)
            frame.seen_else = True
            new_body = []
            frame.branches.append((None, new_body))
            bodies[-1] = new_body

        elif keyword == "endif":
            frame = _require_close_if(stack, tok)
            bodies.pop()
            stack.pop()
            node = IfNode(
                branches=list(frame.branches),
                line=frame.opener.line,
                col=frame.opener.col,
            )
            current_body().append(node)

        elif keyword == "for":
            var, iterable = _parse_for_target(rest, tok.line, tok.col)
            frame = _ForFrame(opener=tok, var=var, iterable=iterable)
            stack.append(frame)
            bodies.append(frame.body)

        elif keyword == "endfor":
            frame = _require_close_for(stack, tok)
            bodies.pop()
            stack.pop()
            node = ForNode(
                var=frame.var,
                iterable=frame.iterable,
                body=frame.body,
                line=frame.opener.line,
                col=frame.opener.col,
            )
            current_body().append(node)

        elif keyword == "include":
            name = _parse_include_name(rest, tok.line, tok.col)
            current_body().append(IncludeNode(name, tok.line, tok.col))

        else:
            raise TemplateSyntaxError(f"unknown tag '{keyword}'", tok.line, tok.col)

    if stack:
        opener = stack[0].opener
        kind = "if" if isinstance(stack[0], _IfFrame) else "for"
        raise TemplateSyntaxError(f"unclosed '{kind}'", opener.line, opener.col)

    return TemplateNode(body=root, line=1, col=1)


def _require_if_frame(stack: list[_Frame], tok: Token, kw: str) -> _IfFrame:
    """Return the top frame if it is an open if-chain, else raise at ``tok``."""

    if not stack or not isinstance(stack[-1], _IfFrame):
        raise TemplateSyntaxError(f"unexpected '{kw}'", tok.line, tok.col)
    return stack[-1]


def _require_close_if(stack: list[_Frame], tok: Token) -> _IfFrame:
    """Return the top frame for an ``endif``, else raise (mismatch/stray) at ``tok``."""

    if not stack:
        raise TemplateSyntaxError("unexpected 'endif'", tok.line, tok.col)
    top = stack[-1]
    if not isinstance(top, _IfFrame):
        raise TemplateSyntaxError("mismatched 'endif'", tok.line, tok.col)
    return top


def _require_close_for(stack: list[_Frame], tok: Token) -> _ForFrame:
    """Return the top frame for an ``endfor``, else raise (mismatch/stray) at ``tok``."""

    if not stack:
        raise TemplateSyntaxError("unexpected 'endfor'", tok.line, tok.col)
    top = stack[-1]
    if not isinstance(top, _ForFrame):
        raise TemplateSyntaxError("mismatched 'endfor'", tok.line, tok.col)
    return top
