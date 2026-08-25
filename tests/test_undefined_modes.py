"""Strict vs lenient parity across interp/if/for + default intercept (AC-12/20)."""

from __future__ import annotations

from collections.abc import Mapping

import pytest
from template_engine import Template
from template_engine.errors import TemplateRuntimeError


def lenient(src: str, ctx: Mapping[str, object] | None = None) -> str:
    return Template(src, strict_undefined=False).render(ctx or {})


def strict(src: str, ctx: Mapping[str, object] | None = None) -> str:
    return Template(src, strict_undefined=True).render(ctx or {})


# --- E. parity: ONE mechanism, three sites ----------------------------------


def test_interp_missing_strict_vs_lenient() -> None:
    # E32.
    assert lenient("{{ x }}") == ""
    with pytest.raises(TemplateRuntimeError):
        strict("{{ x }}")


def test_if_missing_strict_vs_lenient() -> None:
    # E33: lenient treats missing condition as falsy.
    assert lenient("{% if x %}Y{% else %}N{% endif %}") == "N"
    with pytest.raises(TemplateRuntimeError):
        strict("{% if x %}Y{% endif %}")


def test_for_missing_strict_vs_lenient() -> None:
    # E34: lenient iterates nothing.
    assert lenient("[{% for i in x %}{{ i }}{% endfor %}]") == "[]"
    with pytest.raises(TemplateRuntimeError):
        strict("{% for i in x %}{{ i }}{% endfor %}")


def test_lenient_rule_uniform_across_sites() -> None:
    # E35: identical missing behaviour at all three sites (documented choice).
    assert lenient("{{ x }}") == ""
    assert lenient("{% if x %}T{% endif %}") == ""
    assert lenient("{% for i in x %}T{% endfor %}") == ""


def test_default_intercepts_in_lenient_and_strict() -> None:
    # E36: default intercepts the missing name even in lenient mode, before coercion;
    # and it also satisfies strict mode (no undefined reaches coercion).
    assert lenient('{{ x | default("d") }}') == "d"
    assert strict('{{ x | default("d") }}') == "d"


def test_missing_deep_in_chain_obeys_switch() -> None:
    # E37.
    ctx = {"a": {"b": {}}}
    assert lenient("{{ a.b.missing }}", ctx) == ""
    with pytest.raises(TemplateRuntimeError):
        strict("{{ a.b.missing }}", ctx)


def test_key_mapping_to_none_falls_back() -> None:
    # K68: a key that maps to None triggers default (like a genuinely missing one).
    assert lenient('{{ v | default("d") }}', {"v": None}) == "d"
