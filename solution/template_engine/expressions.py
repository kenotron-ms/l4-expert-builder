"""Expression grammar: sub-lexer, ``Expr`` AST, and recursive-descent parser.

This module parses the mini-language used inside ``{{ ... }}`` interpolations and
inside the bodies of ``if`` / ``elif`` / ``for`` / ``include`` tags. It owns ONLY
the expression side; block matching lives in :mod:`parser`. Every public entry
point takes the construct's ``(line, col)`` (the position of its opening ``{`` as
recorded by the lexer) and raises :class:`TemplateSyntaxError` anchored there for
ANY malformed input (dangling operator, unbalanced bracket, missing filter name,
etc.) -- never a bare ``ValueError`` (slot_1 SOLUTION D2-D4; AC-14).

Grammar (recursive descent, hand-rolled -- NO ``eval``/``exec``/``ast`` per AC-18):

    interpolation := or_expr ( "|" filter_call )*        # filters top-level only
    or_expr       := and_expr ( "or" and_expr )*
    and_expr      := not_expr ( "and" not_expr )*
    not_expr      := "not" not_expr | comparison
    comparison    := primary ( CMP primary )?            # one comparison, non-chained
    primary       := literal | path
    path          := NAME ( "." NAME | "[" or_expr "]" )*
    literal       := STRING | INT | FLOAT | "true" | "false" | "none"
    filter_call   := NAME ( "(" [ literal ( "," literal )* ] ")" )?

Precedence: ``not`` > ``and`` > ``or``; a single (non-chained) comparison sits
between ``not`` and its operands. Filter arguments are literals only (AC-9).

Access shape only (AC-5): the parser records ``GetAttr``/``GetItem`` chains but
does NOT resolve them -- mapping-vs-attribute, security, and missing-key semantics
are the runtime's job (task 05). :func:`lower_path` lowers a ``Name``/``GetAttr``/
``GetItem`` chain into the ``(root, segments)`` form that task 05's ``resolve_path``
consumes (``segments`` entries are ``("dot", name)`` or ``("item", value)``), so the
spiked resolver is reused as-is.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .errors import TemplateSyntaxError

# ---------------------------------------------------------------------------
# Expr AST (frozen dataclasses)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Literal:
    """A constant value: string, int, float, bool, or ``None``."""

    value: str | int | float | bool | None


@dataclass(frozen=True)
class Name:
    """The root segment of a path (a bare identifier)."""

    name: str


@dataclass(frozen=True)
class GetAttr:
    """Dotted access ``target.attr``."""

    target: Expr
    attr: str


@dataclass(frozen=True)
class GetItem:
    """Bracket access ``target[key]``; ``key`` is itself an :class:`Expr`."""

    target: Expr
    key: Expr


@dataclass(frozen=True)
class Not:
    """Logical negation ``not operand``."""

    operand: Expr


@dataclass(frozen=True)
class BoolOp:
    """A boolean combination ``left <op> right`` with ``op`` in ``{"and","or"}``."""

    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Compare:
    """A single comparison ``left <op> right`` (``==`` ``!=`` ``<`` ``<=`` ``>`` ``>=``)."""

    op: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class FilterCall:
    """One stage of a filter pipeline; ``args`` are literal exprs (AC-9)."""

    name: str
    args: list[Expr] = field(default_factory=list)


@dataclass(frozen=True)
class Filtered:
    """A source expression piped through an ordered filter pipeline."""

    source: Expr
    pipeline: list[FilterCall]


Expr = Literal | Name | GetAttr | GetItem | Not | BoolOp | Compare | Filtered


# ---------------------------------------------------------------------------
# Expression sub-lexer
# ---------------------------------------------------------------------------

_COMPARE_OPS = {"==", "!=", "<=", ">=", "<", ">"}
_KEYWORDS = {"and", "or", "not", "true", "false", "none", "in"}


@dataclass(frozen=True)
class _ETok:
    """An expression token: ``kind`` plus its literal ``text``.

    Kinds: ``name`` | ``string`` | ``number`` | ``op`` | ``eof``. Keywords
    (``and``/``or``/``not``/``true``/``false``/``none``/``in``) arrive as ``name``
    tokens and are classified by the parser.
    """

    kind: str
    text: str


def _lex_expr(text: str, line: int, col: int) -> list[_ETok]:
    """Tokenize an expression string into ``_ETok`` values, ``eof`` terminated.

    Raises :class:`TemplateSyntaxError` anchored at ``(line, col)`` on an
    unterminated string or an unrecognized character.
    """

    toks: list[_ETok] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        # Double-quoted string literal.
        if ch == '"':
            j = i + 1
            buf: list[str] = []
            while j < n and text[j] != '"':
                if text[j] == "\\" and j + 1 < n:
                    nxt = text[j + 1]
                    buf.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                    j += 2
                    continue
                buf.append(text[j])
                j += 1
            if j >= n:
                raise TemplateSyntaxError("unterminated string literal", line, col)
            toks.append(_ETok("string", "".join(buf)))
            i = j + 1
            continue
        # Number (int or float). A leading digit is required; unary sign is not
        # part of the grammar (AC-6 needs only literals/paths and their combos).
        if ch.isdigit():
            j = i
            saw_dot = False
            while j < n and (text[j].isdigit() or (text[j] == "." and not saw_dot)):
                if text[j] == ".":
                    # Only treat as a decimal point when a digit follows; otherwise
                    # it is attribute access on a number-like name (not in grammar),
                    # so stop the number here.
                    if j + 1 >= n or not text[j + 1].isdigit():
                        break
                    saw_dot = True
                j += 1
            toks.append(_ETok("number", text[i:j]))
            i = j
            continue
        # Identifier / keyword.
        if ch.isalpha() or ch == "_":
            j = i
            while j < n and (text[j].isalnum() or text[j] == "_"):
                j += 1
            toks.append(_ETok("name", text[i:j]))
            i = j
            continue
        # Two-char comparison operators.
        two = text[i : i + 2]
        if two in _COMPARE_OPS:
            toks.append(_ETok("op", two))
            i += 2
            continue
        # Single-char operators / punctuation.
        if ch in "<>.[]()|,":
            toks.append(_ETok("op", ch))
            i += 1
            continue
        raise TemplateSyntaxError(f"unexpected character {ch!r} in expression", line, col)
    toks.append(_ETok("eof", ""))
    return toks


# ---------------------------------------------------------------------------
# Recursive-descent parser
# ---------------------------------------------------------------------------


class _Parser:
    """A single-use recursive-descent parser over a token list.

    All syntax faults raise :class:`TemplateSyntaxError` anchored at the
    construct coordinates ``(line, col)`` supplied by the caller.
    """

    def __init__(self, toks: list[_ETok], line: int, col: int) -> None:
        self._toks = toks
        self._i = 0
        self._line = line
        self._col = col

    # --- token helpers -----------------------------------------------------

    def _peek(self) -> _ETok:
        return self._toks[self._i]

    def _advance(self) -> _ETok:
        tok = self._toks[self._i]
        self._i += 1
        return tok

    def _at_op(self, text: str) -> bool:
        tok = self._peek()
        return tok.kind == "op" and tok.text == text

    def _at_keyword(self, kw: str) -> bool:
        tok = self._peek()
        return tok.kind == "name" and tok.text == kw

    def _error(self, msg: str) -> TemplateSyntaxError:
        return TemplateSyntaxError(msg, self._line, self._col)

    # --- entry points ------------------------------------------------------

    def parse_interpolation(self) -> Expr:
        """Parse a full interpolation: an expression plus optional filters."""

        expr = self._parse_or()
        pipeline: list[FilterCall] = []
        while self._at_op("|"):
            self._advance()
            pipeline.append(self._parse_filter_call())
        self._expect_eof()
        if pipeline:
            return Filtered(source=expr, pipeline=pipeline)
        return expr

    def parse_bare(self) -> Expr:
        """Parse a filter-free expression (used for ``if``/``elif`` conditions)."""

        expr = self._parse_or()
        self._expect_eof()
        return expr

    def _expect_eof(self) -> None:
        tok = self._peek()
        if tok.kind != "eof":
            shown = tok.text if tok.text else tok.kind
            raise self._error(f"unexpected trailing input {shown!r} in expression")

    # --- boolean / comparison precedence ----------------------------------

    def _parse_or(self) -> Expr:
        left = self._parse_and()
        while self._at_keyword("or"):
            self._advance()
            right = self._parse_and()
            left = BoolOp(op="or", left=left, right=right)
        return left

    def _parse_and(self) -> Expr:
        left = self._parse_not()
        while self._at_keyword("and"):
            self._advance()
            right = self._parse_not()
            left = BoolOp(op="and", left=left, right=right)
        return left

    def _parse_not(self) -> Expr:
        if self._at_keyword("not"):
            self._advance()
            return Not(operand=self._parse_not())
        return self._parse_comparison()

    def _parse_comparison(self) -> Expr:
        left = self._parse_primary()
        tok = self._peek()
        if tok.kind == "op" and tok.text in _COMPARE_OPS:
            self._advance()
            right = self._parse_primary()
            return Compare(op=tok.text, left=left, right=right)
        return left

    # --- primaries: literals and paths ------------------------------------

    def _parse_primary(self) -> Expr:
        tok = self._peek()
        if tok.kind == "string":
            self._advance()
            return Literal(tok.text)
        if tok.kind == "number":
            self._advance()
            return Literal(self._parse_number(tok.text))
        if tok.kind == "name":
            if tok.text in {"true", "false", "none"}:
                self._advance()
                return Literal({"true": True, "false": False, "none": None}[tok.text])
            if tok.text in _KEYWORDS:
                raise self._error(f"unexpected keyword '{tok.text}' in expression")
            return self._parse_path()
        if tok.kind == "eof":
            raise self._error("unexpected end of expression")
        shown = tok.text if tok.text else tok.kind
        raise self._error(f"unexpected token {shown!r} in expression")

    def _parse_number(self, text: str) -> int | float:
        if "." in text:
            return float(text)
        return int(text)

    def _parse_path(self) -> Expr:
        tok = self._advance()  # the root NAME (already validated as a name)
        node: Expr = Name(tok.text)
        while True:
            if self._at_op("."):
                self._advance()
                attr = self._peek()
                if attr.kind != "name" or attr.text in _KEYWORDS:
                    raise self._error("expected attribute name after '.'")
                self._advance()
                node = GetAttr(target=node, attr=attr.text)
            elif self._at_op("["):
                self._advance()
                key = self._parse_or()
                if not self._at_op("]"):
                    raise self._error("unbalanced '[' -- expected ']'")
                self._advance()
                node = GetItem(target=node, key=key)
            else:
                break
        return node

    # --- filter pipeline ---------------------------------------------------

    def _parse_filter_call(self) -> FilterCall:
        tok = self._peek()
        if tok.kind != "name" or tok.text in _KEYWORDS:
            raise self._error("expected filter name after '|'")
        self._advance()
        name = tok.text
        args: list[Expr] = []
        if self._at_op("("):
            self._advance()
            if not self._at_op(")"):
                args.append(self._parse_literal_arg())
                while self._at_op(","):
                    self._advance()
                    args.append(self._parse_literal_arg())
            if not self._at_op(")"):
                raise self._error(f"unbalanced '(' in filter '{name}' -- expected ')'")
            self._advance()
        return FilterCall(name=name, args=args)

    def _parse_literal_arg(self) -> Expr:
        tok = self._peek()
        if tok.kind == "string":
            self._advance()
            return Literal(tok.text)
        if tok.kind == "number":
            self._advance()
            return Literal(self._parse_number(tok.text))
        if tok.kind == "name" and tok.text in {"true", "false", "none"}:
            self._advance()
            return Literal({"true": True, "false": False, "none": None}[tok.text])
        shown = tok.text if tok.text else tok.kind
        raise self._error(f"filter argument must be a literal, got {shown!r}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def parse_expression(text: str, line: int, col: int) -> Expr:
    """Parse an interpolation body (expression + optional filter pipeline).

    ``(line, col)`` are the construct's coordinates; any malformed expression
    raises :class:`TemplateSyntaxError` anchored there (AC-14).
    """

    toks = _lex_expr(text, line, col)
    return _Parser(toks, line, col).parse_interpolation()


def parse_for_target(text: str, line: int, col: int) -> tuple[str, Expr]:
    """Parse a ``for`` target ``<name> in <expr>`` -> ``(var_name, iterable_expr)``.

    The loop variable must be a bare identifier; the iterable is a filter-free
    expression. Anchored errors on missing ``in``, a bad variable name, or a
    malformed iterable.
    """

    toks = _lex_expr(text, line, col)
    # Loop variable: a single NAME that is not a keyword.
    if not toks or toks[0].kind != "name" or toks[0].text in _KEYWORDS:
        raise TemplateSyntaxError("for loop target must start with a variable name", line, col)
    var = toks[0].text
    # Next token must be the 'in' keyword.
    if len(toks) < 2 or toks[1].kind != "name" or toks[1].text != "in":
        raise TemplateSyntaxError("expected 'in' in for loop target", line, col)
    rest = toks[2:]  # still eof-terminated
    if rest and rest[0].kind == "eof":
        raise TemplateSyntaxError("expected an iterable expression after 'in'", line, col)
    iterable = _Parser(rest, line, col).parse_bare()
    return var, iterable


def parse_include_name(text: str, line: int, col: int) -> str:
    """Parse an ``include`` payload ``"name"`` -> the literal name string.

    The payload must be a single double-quoted string literal (AC access to a
    named template). Anything else is a syntax error anchored at the construct.
    """

    toks = _lex_expr(text, line, col)
    if not toks or toks[0].kind != "string":
        raise TemplateSyntaxError("include name must be a quoted string", line, col)
    if len(toks) < 2 or toks[1].kind != "eof":
        raise TemplateSyntaxError("unexpected trailing input after include name", line, col)
    return toks[0].text


def lower_path(expr: Expr) -> tuple[str, list[tuple[str, object]]]:
    """Lower a ``Name``/``GetAttr``/``GetItem`` chain to ``(root, segments)``.

    Segments are ``("dot", name)`` or ``("item", value)`` -- exactly the shape
    task 05's ``resolve_path`` consumes, so the spiked resolver is reused as-is.
    A ``GetItem`` key that is not a plain :class:`Literal` raises ``ValueError``
    (dynamic index keys are out of scope for the reused resolver). This is a pure
    helper for the runtime; it never raises ``TemplateSyntaxError``.
    """

    segments: list[tuple[str, object]] = []
    node = expr
    while True:
        if isinstance(node, Name):
            segments.reverse()
            return node.name, segments
        if isinstance(node, GetAttr):
            segments.append(("dot", node.attr))
            node = node.target
            continue
        if isinstance(node, GetItem):
            key = node.key
            if not isinstance(key, Literal):
                raise ValueError("cannot lower GetItem with a non-literal key")
            segments.append(("item", key.value))
            node = node.target
            continue
        raise ValueError(f"not a path expression: {type(node).__name__}")
