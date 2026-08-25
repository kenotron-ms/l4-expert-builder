"""Public API surface: names, ``__all__``, error hierarchy, signatures (AC-1..AC-4)."""

from __future__ import annotations

import inspect

import template_engine
from template_engine import (
    Environment,
    Template,
    TemplateError,
    TemplateRuntimeError,
    TemplateSyntaxError,
)


def test_all_exports_the_five_public_names() -> None:
    assert set(template_engine.__all__) == {
        "Template",
        "Environment",
        "TemplateError",
        "TemplateSyntaxError",
        "TemplateRuntimeError",
    }


def test_all_names_are_importable_from_package() -> None:
    for name in template_engine.__all__:
        assert getattr(template_engine, name) is not None


def test_error_hierarchy() -> None:
    # AC-1/AC-2: one base, two leaves, all under Exception.
    assert issubclass(TemplateError, Exception)
    assert issubclass(TemplateSyntaxError, TemplateError)
    assert issubclass(TemplateRuntimeError, TemplateError)
    # The two leaves are distinct siblings.
    assert not issubclass(TemplateSyntaxError, TemplateRuntimeError)
    assert not issubclass(TemplateRuntimeError, TemplateSyntaxError)


def test_syntax_error_carries_position() -> None:
    err = TemplateSyntaxError("boom", 3, 7)
    assert err.msg == "boom"
    assert err.line == 3
    assert err.col == 7
    assert "line 3" in str(err)
    assert "col 7" in str(err)


def test_template_signature() -> None:
    # AC-3: exact public signature.
    sig = inspect.signature(Template.__init__)
    params = sig.parameters
    assert list(params) == [
        "self",
        "source",
        "autoescape",
        "strict_undefined",
        "environment",
    ]
    assert params["autoescape"].default is False
    assert params["strict_undefined"].default is False
    assert params["environment"].default is None
    # keyword-only flags.
    assert params["autoescape"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["strict_undefined"].kind is inspect.Parameter.KEYWORD_ONLY


def test_template_render_signature() -> None:
    sig = inspect.signature(Template.render)
    params = sig.parameters
    assert list(params) == ["self", "context"]
    assert params["context"].default is None


def test_environment_signature() -> None:
    # AC-4: exact public signature.
    sig = inspect.signature(Environment.__init__)
    params = sig.parameters
    assert list(params) == [
        "self",
        "loader",
        "filters",
        "autoescape",
        "strict_undefined",
    ]
    assert params["loader"].default is None
    assert params["filters"].default is None
    assert params["autoescape"].default is False
    assert params["strict_undefined"].default is False


def test_environment_public_methods_present() -> None:
    for name in ("add_filter", "from_string", "get_template", "render"):
        assert callable(getattr(Environment, name))


def test_public_callables_have_docstrings() -> None:
    # AC-24: public classes/functions carry docstrings.
    for obj in (
        Template,
        Environment,
        TemplateError,
        TemplateSyntaxError,
        TemplateRuntimeError,
    ):
        assert (obj.__doc__ or "").strip(), f"{obj.__name__} missing docstring"
    for meth in (
        Template.render,
        Environment.add_filter,
        Environment.from_string,
        Environment.get_template,
        Environment.render,
    ):
        assert (meth.__doc__ or "").strip(), f"{meth.__qualname__} missing docstring"


def test_smoke_construct_and_render() -> None:
    # AS-3: importable, constructs, renders.
    tmpl = Template("Hello {{ name }}!")
    assert tmpl.render({"name": "World"}) == "Hello World!"
