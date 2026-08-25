"""Includes: loader resolve, splice, per-env cache, nesting, cycle (AC-8, AC-16)."""

from __future__ import annotations

import pytest
from template_engine import Environment
from template_engine.errors import TemplateRuntimeError


def test_include_splices_named_template() -> None:
    templates = {
        "main": 'A{% include "part" %}B',
        "part": "[PART]",
    }
    env = Environment(loader=lambda name: templates[name])
    assert env.render("main") == "A[PART]B"


def test_include_sees_current_context() -> None:
    templates = {
        "main": '{% include "greet" %}',
        "greet": "Hi {{ name }}",
    }
    env = Environment(loader=lambda name: templates[name])
    assert env.render("main", {"name": "Sam"}) == "Hi Sam"


def test_include_inside_loop_sees_loop_binding() -> None:
    templates = {
        "main": '{% for x in xs %}{% include "item" %}{% endfor %}',
        "item": "<{{ x }}>",
    }
    env = Environment(loader=lambda name: templates[name])
    assert env.render("main", {"xs": [1, 2, 3]}) == "<1><2><3>"


def test_loader_called_once_per_name_cache() -> None:
    calls: list[str] = []

    templates = {
        "main": '{% for x in xs %}{% include "item" %}{% endfor %}',
        "item": "x",
    }

    def loader(name: str) -> str:
        calls.append(name)
        return templates[name]

    env = Environment(loader=loader)
    env.render("main", {"xs": [1, 2, 3, 4]})
    # 'item' compiled once despite being included four times.
    assert calls.count("item") == 1
    assert calls.count("main") == 1


def test_nested_includes() -> None:
    templates = {
        "a": 'A{% include "b" %}',
        "b": 'B{% include "c" %}',
        "c": "C",
    }
    env = Environment(loader=lambda name: templates[name])
    assert env.render("a") == "ABC"


def test_include_cycle_becomes_runtime_error() -> None:
    # AC-16: an include cycle bottoms out in RecursionError -> TemplateRuntimeError.
    templates = {
        "a": 'A{% include "b" %}',
        "b": 'B{% include "a" %}',
    }
    env = Environment(loader=lambda name: templates[name])
    with pytest.raises(TemplateRuntimeError):
        env.render("a")


def test_include_without_loader_raises_runtime_error() -> None:
    env = Environment()  # no loader
    tmpl = env.from_string('{% include "x" %}')
    with pytest.raises(TemplateRuntimeError):
        tmpl.render({})


def test_bare_template_include_raises_runtime_error() -> None:
    from template_engine import Template

    tmpl = Template('{% include "x" %}')  # no environment at all
    with pytest.raises(TemplateRuntimeError):
        tmpl.render({})
