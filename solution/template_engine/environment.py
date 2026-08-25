"""The public :class:`Environment` class: filter registry + loader/cache (AC-4).

An ``Environment`` owns three things the rest of the engine wires against:

* **Filter registry (AC-10).** ``self.filters`` starts as a copy of
  :data:`runtime.BUILTIN_FILTERS` overlaid with any user ``filters`` mapping.
  :meth:`add_filter` mutates it. Because lookup is by name, a user filter with
  the same name SHADOWS a built-in. This mapping is passed straight into the
  renderer (and thence :func:`runtime.eval_expr`).

* **Template factory + default flags (ambiguity 3, AC-22).** Templates created
  via :meth:`from_string` / :meth:`get_template` inherit the environment's
  ``autoescape`` / ``strict_undefined`` -- forwarded as EXPLICIT arguments so a
  bare ``Template(source)`` (which never escapes) is unaffected. The
  environment is threaded onto each template so includes resolve through this
  same environment.

* **Loader + per-name cache (AC-8, AC-13, AC-19).** :meth:`get_template` fetches
  source via the consumer-supplied ``loader(name)`` and compiles a
  :class:`Template` ONCE per name, caching the result. ``render(name, ...)`` and
  ``{% include %}`` both go through this cache, so a template compiles at most
  once per name. The engine performs no I/O itself -- all reads go through the
  loader.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .runtime import BUILTIN_FILTERS
from .template import Template

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping


class Environment:
    """Filter registry, template factory, and loader/cache for includes (AC-4)."""

    def __init__(
        self,
        loader: Callable[[str], str] | None = None,
        filters: Mapping[str, Callable[..., Any]] | None = None,
        autoescape: bool = False,
        strict_undefined: bool = False,
    ) -> None:
        """Build the environment.

        ``loader`` maps a template name to its source (consumer-supplied; the
        engine does no I/O of its own, AC-19). ``filters`` overlays the built-in
        registry. ``autoescape`` / ``strict_undefined`` become the defaults for
        templates this environment creates.
        """
        self.loader: Callable[[str], str] | None = loader
        self.autoescape: bool = autoescape
        self.strict_undefined: bool = strict_undefined
        # Built-ins first, user filters overlaid (user shadows built-in, AC-10).
        self.filters: dict[str, Callable[..., Any]] = dict(BUILTIN_FILTERS)
        if filters is not None:
            self.filters.update(filters)
        self._cache: dict[str, Template] = {}

    def add_filter(self, name: str, fn: Callable[..., Any]) -> None:
        """Register (or override) a filter by ``name`` (AC-10).

        A name already used by a built-in is replaced, so users can shadow
        built-ins.
        """
        self.filters[name] = fn

    def from_string(self, source: str) -> Template:
        """Compile ``source`` into a :class:`Template` bound to this environment.

        The template inherits this environment's ``autoescape`` /
        ``strict_undefined`` (forwarded explicitly, ambiguity 3 / AC-22) and is
        wired to this environment so its includes resolve through the shared
        loader/cache. Syntax errors surface here (compile-at-construction).
        """
        return Template(
            source,
            autoescape=self.autoescape,
            strict_undefined=self.strict_undefined,
            environment=self,
        )

    def get_template(self, name: str) -> Template:
        """Return the compiled template for ``name``, compiling once and caching.

        The first call fetches source via ``loader(name)`` and compiles a
        :class:`Template`; later calls (including those made by
        ``{% include %}``) return the cached instance, so each name compiles at
        most once (AC-8, AC-13). Requires a loader.
        """
        cached = self._cache.get(name)
        if cached is not None:
            return cached
        if self.loader is None:
            from .errors import TemplateRuntimeError

            raise TemplateRuntimeError(f"cannot load template {name!r}: environment has no loader")
        source = self.loader(name)
        template = self.from_string(source)
        self._cache[name] = template
        return template

    def render(self, name: str, context: Mapping[str, Any] | None = None) -> str:
        """Load (once) and render the named template against ``context``."""
        return self.get_template(name).render(context)
