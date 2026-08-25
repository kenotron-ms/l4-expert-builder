"""Error-wrapping CLOSURE: only TemplateRuntimeError escapes render (AC-16).

Every fault type reachable during a render (Key/Attribute/Index/Type/Recursion
and an arbitrary filter exception) must surface as :class:`TemplateRuntimeError`
and nothing else (EDGE_CASES slot_2 I).
"""

from __future__ import annotations

import pytest
from template_engine import Environment, Template
from template_engine.errors import TemplateRuntimeError


class Boom:
    """An object whose attribute access raises to probe the closure boundary."""

    @property
    def explode(self) -> object:
        raise ValueError("attribute side-effect blew up")


def test_keyerror_path_wrapped() -> None:
    # 57: strict missing dict key -> TRE.
    with pytest.raises(TemplateRuntimeError):
        Template("{{ a.missing }}", strict_undefined=True).render({"a": {"x": 1}})


def test_indexerror_wrapped() -> None:
    # 59: out-of-range with strict -> TRE.
    with pytest.raises(TemplateRuntimeError):
        Template("{{ a[9] }}", strict_undefined=True).render({"a": [1]})


def test_typeerror_wrapped() -> None:
    # 60: indexing a non-indexable -> TRE.
    with pytest.raises(TemplateRuntimeError):
        Template("{{ a[0] }}").render({"a": 5})


def test_non_iterable_for_wrapped() -> None:
    # 60: non-iterable loop -> TRE.
    with pytest.raises(TemplateRuntimeError):
        Template("{% for i in n %}{{ i }}{% endfor %}").render({"n": 5})


def test_arbitrary_attribute_fault_wrapped() -> None:
    # An attribute getter that raises ValueError must be wrapped, not leak.
    with pytest.raises(TemplateRuntimeError):
        Template("{{ x.explode }}").render({"x": Boom()})


def test_filter_fault_wrapped() -> None:
    # 62: filter internal exception of any type -> TRE.
    env = Environment()
    env.add_filter("kaboom", lambda _v: (_ for _ in ()).throw(RuntimeError("x")))
    with pytest.raises(TemplateRuntimeError):
        env.from_string("{{ v | kaboom }}").render({"v": 1})


def test_recursion_cycle_wrapped() -> None:
    # 61: include cycle -> RecursionError -> TRE (not raw).
    templates = {"a": '{% include "a" %}'}
    env = Environment(loader=lambda name: templates[name])
    with pytest.raises(TemplateRuntimeError):
        env.render("a")


def test_only_template_runtime_error_escapes() -> None:
    # 63: closure property -- the exception type is exactly TemplateRuntimeError
    # (or a subclass), never a raw builtin.
    with pytest.raises(TemplateRuntimeError) as excinfo:
        Template("{{ a[0] }}").render({"a": 5})
    assert type(excinfo.value) is TemplateRuntimeError
