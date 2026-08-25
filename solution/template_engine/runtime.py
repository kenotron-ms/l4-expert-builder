"""Render-time runtime: ``Resolution`` carrier, path resolver, filters, coercion.

This module owns Hard Part 2 -- the render-time contract that the renderer
(task 06) drives. It is REUSED near-verbatim from the recommended spike
(``.ai/hard_parts/slot_2/approach_3/runtime.py``): a typed :class:`Resolution`
tagged union, a security-checked :func:`resolve_path`, the data-aware filter
pipeline (:func:`apply_filters` with a special-cased ``default``), the three
coercion choke points (:func:`coerce_interp` / :func:`coerce_if` /
:func:`coerce_for`), and the single structural :func:`render_boundary` that
guarantees ONLY :class:`TemplateRuntimeError` escapes a render (AC-16).

Adaptations from the spike:
- Local error classes deleted; :class:`TemplateRuntimeError` is imported from
  :mod:`template_engine.errors` (single source of truth).
- ``default`` is registered in :data:`BUILTIN_FILTERS` for discovery (AC-9's
  "built-ins present") while keeping its special-case, data-aware dispatch
  inside :func:`apply_filters` (it must see the :class:`Resolution`, not a
  coerced value).
- :func:`eval_expr` (new) bridges the task-04 :class:`Expr` AST to the spike's
  ``(root, segments)`` resolver and evaluates ``Compare`` / ``BoolOp`` / ``Not``.

Ambiguity 1 resolution (AC-20) -- lenient-undefined is ONE uniform choice,
replicated verbatim across the three ``coerce_*`` functions:
    * interp : missing -> ``""``
    * if     : missing -> ``False``
    * for    : missing -> ``[]`` (no iteration)
``default`` intercepts a missing/None value BEFORE coercion; strict mode raises
:class:`TemplateRuntimeError` at every use site instead of substituting.
"""

from __future__ import annotations

import contextlib
import enum
import html
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

from .errors import TemplateRuntimeError
from .expressions import (
    BoolOp,
    Compare,
    Expr,
    FilterCall,
    Filtered,
    Literal,
    Not,
    lower_path,
)


class Status(enum.Enum):
    """Whether a path resolved to a value (``FOUND``) or was absent (``MISSING``)."""

    FOUND = "found"
    MISSING = "missing"


@dataclass(frozen=True)
class Resolution:
    """A resolved-or-missing value carrier.

    ``status`` distinguishes a genuine value (possibly falsy) from an absent
    name/key/index. ``value`` holds the resolved object when ``FOUND``; ``hint``
    carries the dotted/bracket path for strict-mode error messages.
    """

    status: Status
    value: Any = None
    hint: str = ""

    @property
    def missing(self) -> bool:
        return self.status is Status.MISSING


FOUND = Status.FOUND
MISSING = Status.MISSING


def _is_unsafe(seg: str) -> bool:
    """A segment is refused if it starts with ``_`` (covers dunders and privates)."""
    return seg.startswith("_")


@contextlib.contextmanager
def render_boundary(what: str = "render") -> Iterator[None]:
    """Single structural error-wrapping closure (AC-16).

    Anything raised inside that is not already a :class:`TemplateRuntimeError`
    becomes one. ``RecursionError`` is mapped explicitly (include cycles).
    """
    try:
        yield
    except TemplateRuntimeError:
        raise
    except RecursionError as exc:
        raise TemplateRuntimeError(f"{what}: include recursion detected") from exc
    except Exception as exc:  # noqa: BLE001
        raise TemplateRuntimeError(f"{what}: {type(exc).__name__}: {exc}") from exc


def resolve_path(
    context: Mapping[str, Any],
    root: str,
    segments: list[tuple[str, Any]],
) -> Resolution:
    """Resolve ``root`` + ``segments`` against ``context`` into a :class:`Resolution`.

    Missing-vs-error policy (AC-16 vs AC-20):

    * An absent top-level NAME (``root`` not in ``context``) and an absent
      DOTTED attribute/key (``a.b.c`` where a link is missing) return
      ``MISSING`` -- these are "undefined names" governed by lenient-undefined
      handling (lenient -> ``""``/``False``/``[]``; strict -> raise).
    * A failed BRACKET subscript (absent dict key ``a["nope"]`` or out-of-range
      sequence index ``a[99]``) is a RUNTIME FAILURE, so it raises
      :class:`TemplateRuntimeError` in BOTH lenient and strict mode (AC-16
      names ``KeyError``; ``IndexError`` is the same class of fault).

    Also raises :class:`TemplateRuntimeError` for a security refusal (a
    ``_``-prefixed root or segment), checked BEFORE the access happens on both
    dotted and bracket forms (AC-19). Other genuine faults (``TypeError`` on an
    unsubscriptable value, etc.) propagate and are wrapped by the caller's
    :func:`render_boundary`.
    """
    if _is_unsafe(root):
        raise TemplateRuntimeError(f"access to '{root}' is not allowed")
    if root not in context:
        return Resolution(MISSING, hint=root)
    cur: Any = context[root]
    path = root
    for kind, seg in segments:
        path = f"{path}.{seg}" if kind == "dot" else f"{path}[{seg!r}]"
        if isinstance(seg, str) and _is_unsafe(seg):
            raise TemplateRuntimeError(f"access to '{seg}' is not allowed")
        if kind == "dot":
            if isinstance(cur, Mapping):
                if seg not in cur:
                    return Resolution(MISSING, hint=path)
                cur = cur[seg]
            elif hasattr(cur, seg):
                cur = getattr(cur, seg)
            else:
                return Resolution(MISSING, hint=path)
        else:
            # Bracket index/key access. A failed subscript (absent dict key or
            # out-of-range sequence index) is a RUNTIME FAILURE, not an
            # "undefined name": AC-16 requires KeyError/IndexError to surface as
            # TemplateRuntimeError even in lenient mode (lenient-undefined per
            # AC-20 governs missing NAMES and missing DOTTED paths only). We
            # raise here so the fault is explicit regardless of strict mode; a
            # TypeError on an unsubscriptable value likewise propagates and is
            # wrapped by the caller's render_boundary.
            if isinstance(cur, Mapping):
                if seg not in cur:
                    raise TemplateRuntimeError(f"key {seg!r} not found in {path}")
                cur = cur[seg]
            else:
                try:
                    cur = cur[seg]
                except (IndexError, KeyError) as exc:
                    raise TemplateRuntimeError(f"index {seg!r} out of range in {path}") from exc
                # TypeError raised here -> wrapped by render_boundary
    return Resolution(FOUND, value=cur, hint=path)


# ---- filters: operate on Resolution so default sees the MISSING data state ---


def _default_marker(*_args: Any, **_kwargs: Any) -> Any:
    """Discovery sentinel for ``default``.

    ``default`` is handled specially (data-aware) inside :func:`apply_filters`
    and never actually invoked through this entry; it is registered in
    :data:`BUILTIN_FILTERS` only so the filter set reports it as present (AC-9).
    """
    raise TemplateRuntimeError("'default' is handled by the pipeline, not called directly")


def apply_filters(
    res: Resolution,
    pipeline: list[tuple[str, list[Any]]],
    filters: Mapping[str, Callable[..., Any]],
) -> Resolution:
    """Apply a filter ``pipeline`` to a :class:`Resolution`.

    ``default`` is data-aware: it fires when the current value is MISSING or
    ``None`` and passes falsy-but-present values (``0``/``""``/``[]``/``False``/
    ``{}``) through unchanged. Any other filter sees a concrete value (a still
    -missing value is coerced to ``""`` first). An unknown filter raises
    :class:`TemplateRuntimeError` naming it; a filter that raises ANY exception
    is wrapped into a :class:`TemplateRuntimeError` naming the filter (AC-9,
    AC-10).
    """
    cur = res
    for name, args in pipeline:
        if name == "default":
            fallback = args[0] if args else ""
            if cur.missing or cur.value is None:
                cur = Resolution(FOUND, value=fallback)
            # else pass through unchanged (0/""/[]/False/{})
            continue
        fn = filters.get(name)
        if fn is None:
            raise TemplateRuntimeError(f"unknown filter '{name}'")
        operand: Any = "" if cur.missing else cur.value
        try:
            cur = Resolution(FOUND, value=fn(operand, *args))
        except TemplateRuntimeError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise TemplateRuntimeError(f"filter '{name}' raised: {exc!r}") from exc
    return cur


BUILTIN_FILTERS: dict[str, Callable[..., Any]] = {
    "upper": lambda v: str(v).upper(),
    "lower": lambda v: str(v).lower(),
    "length": lambda v: len(v),
    # Present for discovery (AC-9); dispatched specially in apply_filters.
    "default": _default_marker,
}


# ---- single coercion point for the three use sites -----------------------


def coerce_interp(res: Resolution, *, strict: bool, autoescape: bool) -> str:
    """Coerce a resolved interpolation value to its output string.

    Lenient: missing -> ``""``. Strict: missing -> :class:`TemplateRuntimeError`.
    When ``autoescape`` is on, the result is HTML-escaped with
    ``html.escape(quote=True)`` AFTER the filter pipeline (AC-11).
    """
    if res.missing:
        if strict:
            raise TemplateRuntimeError(f"undefined: {res.hint}")
        out = ""
    else:
        out = str(res.value)
    return html.escape(out, quote=True) if autoescape else out


def coerce_if(res: Resolution, *, strict: bool) -> bool:
    """Coerce a resolved condition to a bool. Lenient: missing -> ``False``."""
    if res.missing:
        if strict:
            raise TemplateRuntimeError(f"undefined: {res.hint}")
        return False
    return bool(res.value)


def coerce_for(res: Resolution, *, strict: bool) -> list[Any]:
    """Coerce a resolved iterable to a materialized ``list``.

    Lenient: missing -> ``[]`` (no iteration). Strings/bytes iterate by element.
    A non-iterable value raises :class:`TemplateRuntimeError`. Generators are
    materialized so the loop can compute ``length``/``last`` (task 06).
    """
    if res.missing:
        if strict:
            raise TemplateRuntimeError(f"undefined: {res.hint}")
        return []
    v = res.value
    if isinstance(v, (str, bytes)):
        return list(v)
    if not isinstance(v, Iterable):
        raise TemplateRuntimeError(f"{v!r} is not iterable")
    return list(v)


# ---- Expr AST -> Resolution bridge ---------------------------------------


def _literal_pipeline(
    pipeline: list[FilterCall],
) -> list[tuple[str, list[Any]]]:
    """Lower a task-04 filter pipeline into ``(name, [literal args])`` tuples.

    Filter arguments are always :class:`Literal` exprs (AC-9), so their values
    are pulled out directly for :func:`apply_filters`.
    """
    out: list[tuple[str, list[Any]]] = []
    for call in pipeline:
        args: list[Any] = []
        for arg in call.args:
            if isinstance(arg, Literal):
                args.append(arg.value)
            else:  # pragma: no cover - parser guarantees literal args
                raise TemplateRuntimeError(f"filter '{call.name}' argument must be a literal")
        out.append((call.name, args))
    return out


def _resolve(expr: Expr, context: Mapping[str, Any]) -> Resolution:
    """Resolve a path/literal ``Expr`` to a :class:`Resolution` (no filters)."""
    if isinstance(expr, Literal):
        return Resolution(FOUND, value=expr.value)
    try:
        root, segments = lower_path(expr)
    except ValueError:
        # Non-literal GetItem key or a non-path expr: evaluate the general way.
        return Resolution(FOUND, value=_eval_value(expr, context))
    return resolve_path(context, root, segments)


def _eval_value(expr: Expr, context: Mapping[str, Any]) -> Any:
    """Evaluate an ``Expr`` to a concrete Python value (lenient: missing -> None).

    Used for operands of comparisons/boolean ops and for dynamic ``GetItem``
    keys. A missing NAME/dotted path becomes ``None`` here (lenient); a failed
    bracket subscript (out-of-range index or absent key) is still a runtime
    failure and raises :class:`TemplateRuntimeError` (AC-16), consistent with
    :func:`resolve_path`.
    """
    if isinstance(expr, Literal):
        return expr.value
    if isinstance(expr, Not):
        return not _truthy(expr.operand, context)
    if isinstance(expr, BoolOp):
        left = _truthy(expr.left, context)
        if expr.op == "and":
            return _eval_value(expr.right, context) if left else False
        # "or"
        return True if left else _eval_value(expr.right, context)
    if isinstance(expr, Compare):
        return _eval_compare(expr, context)
    if isinstance(expr, Filtered):
        res = apply_filters(
            _resolve(expr.source, context),
            _literal_pipeline(expr.pipeline),
            BUILTIN_FILTERS,
        )
        return None if res.missing else res.value
    res = _resolve(expr, context)
    return None if res.missing else res.value


def _truthy(expr: Expr, context: Mapping[str, Any]) -> bool:
    """Boolean value of an ``Expr`` (missing -> ``False``)."""
    if isinstance(expr, Not):
        return not _truthy(expr.operand, context)
    if isinstance(expr, BoolOp):
        left = _truthy(expr.left, context)
        if expr.op == "and":
            return left and _truthy(expr.right, context)
        return left or _truthy(expr.right, context)
    if isinstance(expr, Compare):
        return bool(_eval_compare(expr, context))
    return coerce_if(_resolve(expr, context), strict=False)


_COMPARATORS: dict[str, Callable[[Any, Any], bool]] = {
    "==": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def _eval_compare(expr: Compare, context: Mapping[str, Any]) -> bool:
    """Evaluate a single comparison; a bad op-type pairing propagates to the boundary."""
    left = _eval_value(expr.left, context)
    right = _eval_value(expr.right, context)
    op = _COMPARATORS.get(expr.op)
    if op is None:  # pragma: no cover - parser restricts to _COMPARE_OPS
        raise TemplateRuntimeError(f"unknown comparison operator '{expr.op}'")
    return op(left, right)


def eval_expr(
    expr: Expr,
    context: Mapping[str, Any],
    filters: Mapping[str, Callable[..., Any]],
) -> Resolution:
    """Evaluate any task-04 ``Expr`` to a :class:`Resolution`.

    * ``Literal`` -> ``Resolution(FOUND, value)``.
    * ``Name`` / ``GetAttr`` / ``GetItem`` chain -> lowered and resolved via
      :func:`resolve_path` (preserving the MISSING data state).
    * ``Filtered`` -> resolve the source then :func:`apply_filters` (so
      ``default`` sees the MISSING/None state).
    * ``Not`` / ``BoolOp`` / ``Compare`` -> a ``FOUND`` bool.

    Callers wrap this in :func:`render_boundary`; genuine faults surface as
    :class:`TemplateRuntimeError`.
    """
    if isinstance(expr, Filtered):
        return apply_filters(
            _resolve(expr.source, context),
            _literal_pipeline(expr.pipeline),
            filters,
        )
    if isinstance(expr, (Not, BoolOp, Compare)):
        return Resolution(FOUND, value=_truthy(expr, context))
    if isinstance(expr, Literal):
        return Resolution(FOUND, value=expr.value)
    return _resolve(expr, context)
