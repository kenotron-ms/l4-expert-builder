"""AST node types for the template engine.

The parser (:mod:`parser`) turns the flat token stream from the lexer into a
nested tree of these block-level nodes. Every node carries the 1-based
``line``/``col`` of its ORIGIN token (AC-17): positions originate in the lexer,
are carried on the tokens, and are copied here so later stages (renderer,
error reporting) never recompute them.

Expression internals (``Expr``) are owned by :mod:`expressions` (task 04); the
block nodes here only hold an already-parsed ``Expr`` in their expression slots
and never inspect its shape.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # ``Expr`` is defined by the expression parser (task 04). Importing it only
    # under TYPE_CHECKING keeps this module importable before that lands while
    # still giving static checkers the real type for the expression slots.
    from .expressions import Expr


@dataclass(frozen=True)
class TextNode:
    """Verbatim text between constructs; ``text`` is byte-exact (AC-21)."""

    text: str
    line: int
    col: int


@dataclass(frozen=True)
class InterpNode:
    """An ``{{ expr }}`` interpolation."""

    expr: Expr
    line: int
    col: int


@dataclass(frozen=True)
class IfNode:
    """An if/elif/else chain.

    ``branches`` is an ordered list of ``(cond, body)`` pairs. The optional
    trailing ``else`` branch has ``cond is None``; every other branch's ``cond``
    is a truthy-tested ``Expr``.
    """

    branches: list[tuple[Expr | None, list[Node]]]
    line: int
    col: int


@dataclass(frozen=True)
class ForNode:
    """A ``{% for var in iterable %}...{% endfor %}`` loop."""

    var: str
    iterable: Expr
    body: list[Node]
    line: int
    col: int


@dataclass(frozen=True)
class IncludeNode:
    """An ``{% include "name" %}`` splice; ``name`` is the literal template name."""

    name: str
    line: int
    col: int


@dataclass(frozen=True)
class TemplateNode:
    """Root node: the ordered top-level body of a parsed template."""

    body: list[Node]
    line: int
    col: int


# Union of block-level nodes that may appear inside a body. ``TemplateNode`` is
# the root and is intentionally excluded (it never nests inside a body).
Node = TextNode | InterpNode | IfNode | ForNode | IncludeNode
