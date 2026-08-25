"""template_engine: a dependency-free text/HTML template engine (stdlib-only).

Public API surface. The three error classes are defined in :mod:`errors` and are
always available. ``Template`` and ``Environment`` are wired up in later tasks;
until their modules land, forward imports are guarded so the package still imports
cleanly. The final state exports all five names in ``__all__``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .errors import TemplateError, TemplateRuntimeError, TemplateSyntaxError

if TYPE_CHECKING:
    # For static analysis only: bind ``Template``/``Environment`` as module
    # attributes so ``__all__`` type-checks. At RUNTIME these names are resolved
    # lazily by ``__getattr__`` below (PEP 562), keeping import order one-way.
    from .environment import Environment as Environment
    from .template import Template as Template

__all__ = [
    "Template",
    "Environment",
    "TemplateError",
    "TemplateSyntaxError",
    "TemplateRuntimeError",
]


def __getattr__(name: str) -> Any:
    """Lazily resolve ``Template``/``Environment`` from their modules (PEP 562).

    Those modules are added by later tasks. Resolving them lazily keeps this
    package importable now while still exposing all five public names once the
    modules land. Any other attribute raises the standard ``AttributeError``.
    """
    if name == "Environment":
        from .environment import Environment

        return Environment
    if name == "Template":
        from .template import Template

        return Template
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
