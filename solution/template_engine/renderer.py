"""Renderer: single AST walk, loop-variable binding, includes, whitespace policy.

This module owns the render-time tree walk. It consumes the AST produced by the
parser (:mod:`parser` / :mod:`ast_nodes`, task 03) and drives ALL value work
through the runtime (:mod:`runtime`, task 05): :func:`eval_expr` for evaluation
and :func:`coerce_interp` / :func:`coerce_if` / :func:`coerce_for` for the three
coercion choke points. The entire walk runs inside ONE :func:`render_boundary`
so only :class:`TemplateRuntimeError` can escape a render (AC-16).

Responsibilities that live HERE (built fresh -- no spike implements them):

* **Loop variables (AC-7).** For every ``ForNode`` item the renderer binds the
  loop var AND a ``loop`` object exposing ``index`` (1-based), ``index0``,
  ``first``, ``last`` and ``length`` over the materialized list that
  :func:`coerce_for` returns. Nested loops SHADOW the outer ``loop``/var; the
  outer binding is restored at ``endfor`` via a scoped overlay so nothing leaks
  between iterations or between :func:`render` calls (AC-13).

* **Includes (AC-8, AC-16).** An ``IncludeNode`` is resolved through
  ``env.get_template(name)`` (compile-once/cache -- task 07) and rendered against
  the CURRENT context, so it sees active loop bindings. Includes may nest;
  a cycle drives Python into ``RecursionError`` which :func:`render_boundary`
  maps to :class:`TemplateRuntimeError`. With no environment/loader an include
  raises :class:`TemplateRuntimeError`.

**Whitespace policy (ambiguity 2, AC-21): NO whitespace control / NO trimming.**
Every character outside ``{{ }}`` / ``{% %}`` is emitted verbatim (the lexer
already produces byte-exact ``TextNode.text``), and a template containing no
block tags renders byte-for-byte identical to its source. The renderer never
strips, collapses, or normalizes whitespace.

State isolation (AC-13): the renderer holds no module-level mutable state and
never mutates the caller's ``context``. Loop bindings live in per-scope shallow
copies (:func:`_bind`), so rendering the same ``TemplateNode`` twice with
different contexts cannot leak bindings or flags between calls.

The renderer consumes the AST ONLY; it never invokes the lexer or parser (AC-17).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .ast_nodes import (
    ForNode,
    IfNode,
    IncludeNode,
    InterpNode,
    TemplateNode,
    TextNode,
)
from .runtime import (
    coerce_for,
    coerce_if,
    coerce_interp,
    eval_expr,
    render_boundary,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from .ast_nodes import Node
    from .environment import Environment


@dataclass(frozen=True)
class _Loop:
    """The ``loop`` helper bound inside a ``for`` body (AC-7).

    All counters describe the CURRENT item over the materialized iterable:
    ``index`` is 1-based, ``index0`` is 0-based, ``first``/``last`` flag the
    boundary items, and ``length`` is the total item count.
    """

    index: int
    index0: int
    first: bool
    last: bool
    length: int


def _bind(context: Mapping[str, Any], updates: Mapping[str, Any]) -> dict[str, Any]:
    """Return a shallow overlay of ``context`` with ``updates`` applied.

    A fresh dict is always produced so the caller's mapping is never mutated
    and outer bindings are restored simply by discarding the overlay when the
    scope ends (AC-13). Shadowing an outer ``loop``/var is just an overwrite in
    the copy.
    """
    scope = dict(context)
    scope.update(updates)
    return scope


def _default_filters() -> dict[str, Any]:
    """Filter map to use when there is no environment (built-ins only)."""
    from .runtime import BUILTIN_FILTERS

    return dict(BUILTIN_FILTERS)


def render(
    node: TemplateNode,
    context: Mapping[str, Any],
    *,
    env: Environment | None,
    strict: bool,
    autoescape: bool,
) -> str:
    """Render ``node`` against ``context`` and return the output string.

    ``env`` supplies the filter registry and the include loader/cache (task 07);
    ``strict`` selects strict-vs-lenient undefined handling and ``autoescape``
    toggles HTML escaping of interpolations (both threaded to the runtime
    coercion points). The whole walk is wrapped in a single
    :func:`render_boundary`, so any fault -- including an include cycle's
    ``RecursionError`` -- surfaces as :class:`TemplateRuntimeError` (AC-16).
    """
    filters: Mapping[str, Callable[..., Any]] = (
        env.filters if env is not None else _default_filters()
    )
    out: list[str] = []
    with render_boundary("render"):
        _walk(
            node.body,
            context,
            out=out,
            env=env,
            filters=filters,
            strict=strict,
            autoescape=autoescape,
        )
    return "".join(out)


def _walk(
    body: list[Node],
    context: Mapping[str, Any],
    *,
    out: list[str],
    env: Environment | None,
    filters: Mapping[str, Callable[..., Any]],
    strict: bool,
    autoescape: bool,
) -> None:
    """Walk a body of nodes, appending rendered fragments to ``out``.

    ``context`` is the active binding scope for this body (it already carries
    any enclosing loop bindings). Nested constructs receive scoped overlays so
    their bindings do not escape back into ``context``.
    """
    for child in body:
        if isinstance(child, TextNode):
            # Byte-exact: verbatim, never escaped, never normalized (AC-11/21).
            out.append(child.text)
        elif isinstance(child, InterpNode):
            res = eval_expr(child.expr, context, filters)
            out.append(coerce_interp(res, strict=strict, autoescape=autoescape))
        elif isinstance(child, IfNode):
            _walk_if(
                child,
                context,
                out=out,
                env=env,
                filters=filters,
                strict=strict,
                autoescape=autoescape,
            )
        elif isinstance(child, ForNode):
            _walk_for(
                child,
                context,
                out=out,
                env=env,
                filters=filters,
                strict=strict,
                autoescape=autoescape,
            )
        else:  # IncludeNode
            _walk_include(
                child,
                context,
                out=out,
                env=env,
                strict=strict,
                autoescape=autoescape,
            )


def _walk_if(
    node: IfNode,
    context: Mapping[str, Any],
    *,
    out: list[str],
    env: Environment | None,
    filters: Mapping[str, Callable[..., Any]],
    strict: bool,
    autoescape: bool,
) -> None:
    """Render the first truthy branch; the ``else`` (cond ``None``) is the fallthrough."""
    for cond, branch_body in node.branches:
        if cond is None:
            # else branch: unconditional fallthrough (AC-6).
            _walk(
                branch_body,
                context,
                out=out,
                env=env,
                filters=filters,
                strict=strict,
                autoescape=autoescape,
            )
            return
        res = eval_expr(cond, context, filters)
        if coerce_if(res, strict=strict):
            _walk(
                branch_body,
                context,
                out=out,
                env=env,
                filters=filters,
                strict=strict,
                autoescape=autoescape,
            )
            return


def _walk_for(
    node: ForNode,
    context: Mapping[str, Any],
    *,
    out: list[str],
    env: Environment | None,
    filters: Mapping[str, Callable[..., Any]],
    strict: bool,
    autoescape: bool,
) -> None:
    """Iterate a materialized iterable, binding the loop var + ``loop`` per item.

    ``coerce_for`` materializes the iterable (missing -> ``[]`` in lenient mode,
    non-iterable -> :class:`TemplateRuntimeError`), which lets ``length``/``last``
    be computed up front. An empty iterable renders nothing. Each item runs in a
    scoped overlay so the loop var / ``loop`` shadow any outer binding and are
    discarded at ``endfor`` (AC-7, AC-13).
    """
    res = eval_expr(node.iterable, context, filters)
    items = coerce_for(res, strict=strict)
    length = len(items)
    for index0, item in enumerate(items):
        loop = _Loop(
            index=index0 + 1,
            index0=index0,
            first=index0 == 0,
            last=index0 == length - 1,
            length=length,
        )
        scope = _bind(context, {node.var: item, "loop": loop})
        _walk(
            node.body,
            scope,
            out=out,
            env=env,
            filters=filters,
            strict=strict,
            autoescape=autoescape,
        )


def _walk_include(
    node: IncludeNode,
    context: Mapping[str, Any],
    *,
    out: list[str],
    env: Environment | None,
    strict: bool,
    autoescape: bool,
) -> None:
    """Resolve, render, and splice an included template against the CURRENT context.

    The template is fetched through ``env.get_template`` (compile-once / per-name
    cache, task 07) and rendered with ``context`` -- so it sees the active loop
    bindings. Includes may nest; a cycle drives ``RecursionError`` which the
    enclosing :func:`render_boundary` converts to :class:`TemplateRuntimeError`
    (AC-8, AC-16). With no environment there is no loader, so an include is a
    render-time error.
    """
    if env is None:
        from .errors import TemplateRuntimeError

        raise TemplateRuntimeError(f"include {node.name!r} requires an environment loader")
    included = env.get_template(node.name)
    out.append(
        render(
            included.node,
            context,
            env=env,
            strict=strict,
            autoescape=autoescape,
        )
    )
