"""Exception hierarchy for the template engine.

Single source of truth for all engine errors. The lexer, parser, runtime,
renderer, and environment all import their error types from this module.

Hierarchy (AC-1, AC-2, AC-16):

    Exception
    └── TemplateError
        ├── TemplateSyntaxError   (raised at construction / compile time)
        └── TemplateRuntimeError  (the ONLY error type allowed to cross render())
"""

from __future__ import annotations


class TemplateError(Exception):
    """Base class for all template engine errors."""


class TemplateSyntaxError(TemplateError):
    """Raised at construction for malformed templates.

    Positions are 1-based. ``__init__(self, msg, line, col)`` sets ``self.msg``,
    ``self.line``, and ``self.col`` so callers can inspect the failure location.
    """

    def __init__(self, msg: str, line: int, col: int) -> None:
        super().__init__(f"{msg} (line {line}, col {col})")
        self.msg = msg
        self.line = line
        self.col = col


class TemplateRuntimeError(TemplateError):
    """Raised at render time; the ONLY error type allowed to cross ``render()``."""
