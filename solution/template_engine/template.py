"""The public :class:`Template` class: compile-once / render-many (AC-3, AC-13).

A ``Template`` tokenizes and parses its source AT CONSTRUCTION and stores the
resulting :class:`TemplateNode` (``self.node``). A malformed template therefore
raises :class:`TemplateSyntaxError` at construction time, not at render time
(AC-13/AC-14). :meth:`Template.render` walks the stored AST only -- it never
re-parses -- and holds no mutable state between calls, so the same instance is
safe to render repeatedly with different contexts (AC-13).

**Autoescape / strict inheritance (ambiguity 3, AC-22).** The PUBLIC signature
keeps ``autoescape=False`` / ``strict_undefined=False`` per AC-3, and those
defaults are AUTHORITATIVE: a bare ``Template(source)`` (or one built with an
explicit flag) uses exactly the value in its own constructor call and NEVER
escapes by default, regardless of any environment. The environment supplies the
default only for templates it creates via :meth:`Environment.from_string` /
:meth:`Environment.get_template`, which forward the environment's setting as an
explicit argument. Thus an explicit setting always wins over an inherited one,
and bare ``Template(source)`` never escapes (G49).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from . import renderer
from .lexer import tokenize
from .parser import parse

if TYPE_CHECKING:
    from collections.abc import Mapping

    from .ast_nodes import TemplateNode
    from .environment import Environment


class Template:
    """A compiled template. Parse once at construction; render many (AC-3)."""

    def __init__(
        self,
        source: str,
        *,
        autoescape: bool = False,
        strict_undefined: bool = False,
        environment: Environment | None = None,
    ) -> None:
        """Tokenize + parse ``source`` now, storing the AST (AC-3, AC-13).

        A malformed ``source`` raises :class:`TemplateSyntaxError` here. The
        ``autoescape`` / ``strict_undefined`` flags passed in are stored as the
        effective render-time settings; the environment (if any) is retained so
        includes can resolve through its loader/cache.
        """
        self.source: str = source
        self._autoescape: bool = autoescape
        self._strict: bool = strict_undefined
        self._environment: Environment | None = environment
        # Compile once: tokenize -> parse. Syntax errors surface HERE (AC-13/14).
        self.node: TemplateNode = parse(tokenize(source))

    @property
    def autoescape(self) -> bool:
        """Effective autoescape setting for this compiled template."""
        return self._autoescape

    @property
    def strict_undefined(self) -> bool:
        """Effective strict-undefined setting for this compiled template."""
        return self._strict

    @property
    def environment(self) -> Environment | None:
        """The environment backing includes for this template, if any."""
        return self._environment

    def render(self, context: Mapping[str, Any] | None = None) -> str:
        """Render the stored AST against ``context`` (``None`` -> ``{}``).

        Walks the AST only (no re-parse) and mutates no instance state, so
        repeated calls with different contexts stay isolated (AC-13).
        """
        return renderer.render(
            self.node,
            {} if context is None else context,
            env=self._environment,
            strict=self._strict,
            autoescape=self._autoescape,
        )
