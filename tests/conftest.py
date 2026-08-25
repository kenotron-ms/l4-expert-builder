"""Test configuration: make the ``solution/`` package root importable.

The library lives under ``solution/template_engine`` with no ``sys.path`` hacks
inside the package itself (task 01 decision). Tests add ``solution/`` to the
import path here so ``import template_engine`` resolves.
"""

from __future__ import annotations

import sys
from pathlib import Path

_SOLUTION = Path(__file__).resolve().parent.parent / "solution"
if str(_SOLUTION) not in sys.path:
    sys.path.insert(0, str(_SOLUTION))
