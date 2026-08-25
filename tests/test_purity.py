"""Purity gate: no dynamic-code builtins, stdlib-only imports (AC-18).

AC-18 forbids the dynamic-code-execution builtins ``eval`` / ``exec`` /
``compile`` / ``__import__`` and mandates a stdlib-only library. A naive
substring scan is WRONG here: legitimate identifiers such as ``re.compile`` and
the engine's own ``eval_expr`` contain those substrings. This test therefore
parses each library module with :mod:`ast` and asserts:

* no CALL targets the forbidden builtins as a bare name (``eval(...)`` etc.);
* the forbidden dunder ``__import__`` is never referenced as a name;
* every ``import`` resolves to a standard-library (or first-party
  ``template_engine``/relative) module -- no third-party dependency.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

_PKG = Path(__file__).resolve().parent.parent / "solution" / "template_engine"
_MODULES = sorted(_PKG.glob("*.py"))

_FORBIDDEN_CALLS = {"eval", "exec", "compile", "__import__"}

# First-party + standard-library top-level modules the engine may import.
_FIRST_PARTY = {"template_engine"}
_STDLIB_ALLOWED = {
    "__future__",
    "bisect",
    "contextlib",
    "dataclasses",
    "enum",
    "html",
    "re",
    "typing",
    "collections",
}


def test_modules_discovered() -> None:
    assert _MODULES, "no library modules found to scan"


@pytest.mark.parametrize("path", _MODULES, ids=lambda p: p.name)
def test_no_forbidden_builtin_calls(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FORBIDDEN_CALLS
        ):
            offenders.append(f"{path.name}:{node.lineno} call to {node.func.id}()")
        # Any reference to __import__ as a name (even non-call) is forbidden.
        if isinstance(node, ast.Name) and node.id == "__import__":
            offenders.append(f"{path.name}:{node.lineno} reference to __import__")
    assert not offenders, "forbidden dynamic-code usage: " + "; ".join(offenders)


@pytest.mark.parametrize("path", _MODULES, ids=lambda p: p.name)
def test_imports_are_stdlib_or_first_party(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    bad: list[str] = []
    allowed = _STDLIB_ALLOWED | _FIRST_PARTY | set(sys.stdlib_module_names)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in allowed:
                    bad.append(f"{path.name}:{node.lineno} import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                # Relative (first-party) import: always allowed.
                pass
            else:
                _check_absolute_import(node, allowed, bad, path)
    assert not bad, "non-stdlib import(s): " + "; ".join(bad)


def _check_absolute_import(
    node: ast.ImportFrom,
    allowed: set[str],
    bad: list[str],
    path: Path,
) -> None:
    """Record an absolute ``from ... import`` whose top module is not allowed."""
    module = node.module or ""
    top = module.split(".")[0]
    if top and top not in allowed:
        bad.append(f"{path.name}:{node.lineno} from {module} import ...")
