"""Autoescape: on/off, raw literals, default fallback, ordering, inheritance (AC-11/22)."""

from __future__ import annotations

from template_engine import Environment, Template

_DANGER = "<script>alert('x')&\"y\"</script>"


def test_autoescape_on_escapes_value() -> None:
    out = Template("{{ v }}", autoescape=True).render({"v": _DANGER})
    # The raw markup characters must be gone (no live tags/quotes remain). Note
    # ``&`` legitimately appears as the entity prefix, so it is not asserted absent.
    assert "<script>" not in out
    assert "</script>" not in out
    assert "&lt;script&gt;" in out
    assert "&amp;" in out
    assert "&#x27;" in out  # single quote -> entity
    assert "&quot;" in out  # double quote -> entity
    # No live (unescaped) angle brackets remain.
    assert "<" not in out
    assert ">" not in out


def test_literal_template_text_stays_raw_even_when_on() -> None:
    # G45: text OUTSIDE interpolations is never escaped.
    out = Template('<b>&"x"</b>{{ v }}', autoescape=True).render({"v": "z"})
    assert out.startswith('<b>&"x"</b>')


def test_default_fallback_is_escaped() -> None:
    # G46.
    out = Template('{{ missing | default("<b>") }}', autoescape=True).render({})
    assert out == "&lt;b&gt;"


def test_escape_happens_after_filters() -> None:
    # G47: v="<a>" -> upper -> "<A>" -> escaped.
    out = Template("{{ v | upper }}", autoescape=True).render({"v": "<a>"})
    assert out == "&lt;A&gt;"


def test_autoescape_off_is_raw() -> None:
    out = Template("{{ v }}", autoescape=False).render({"v": _DANGER})
    assert out == _DANGER


def test_bare_template_never_escapes() -> None:
    # G49: no-arg Template never escapes, regardless of any environment.
    assert Template("{{ v }}").render({"v": "<x>"}) == "<x>"


def test_explicit_over_inherited_true_under_false_env() -> None:
    # G49: Template(autoescape=True) escapes even under Environment(autoescape=False).
    env = Environment(autoescape=False)
    tmpl = Template("{{ v }}", autoescape=True, environment=env)
    assert tmpl.render({"v": "<x>"}) == "&lt;x&gt;"


def test_explicit_over_inherited_false_under_true_env() -> None:
    env = Environment(autoescape=True)
    tmpl = Template("{{ v }}", autoescape=False, environment=env)
    assert tmpl.render({"v": "<x>"}) == "<x>"


def test_env_created_templates_inherit_autoescape() -> None:
    env = Environment(autoescape=True)
    assert env.from_string("{{ v }}").render({"v": "<x>"}) == "&lt;x&gt;"


def test_default_autoescape_upper_interaction() -> None:
    # K66: default + autoescape + upper on a missing value.
    out = Template('{{ v | default("<b>") | upper }}', autoescape=True).render({})
    assert out == "&lt;B&gt;"
