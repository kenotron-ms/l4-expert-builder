"""Offset-only lexer + lazy PositionMap (bisect).

Separation of concerns:
- The lexer scans the ORIGINAL source with a fast regex and records only ABSOLUTE
  character OFFSETS on tokens. It never normalizes and never computes line/col.
  Text is emitted verbatim, so byte-exact rendering is free.
- A ``PositionMap`` precomputes line-start offsets ONCE and converts any offset to
  (line, col) on demand via ``bisect``. It applies AC-15's "``\\r`` of ``\\r\\n`` not
  counted" rule during column computation WITHOUT mutating the source, by
  subtracting the count of CRLF-``\\r`` characters that lie on the same line before
  the offset.

This gives O(matches) scan speed AND byte-exactness, while keeping a single source
of truth (offsets) and lazy, cheap position lookup.

Positions ORIGINATE here and are carried forward on tokens (AC-14/15/17/21).
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass

from .errors import TemplateSyntaxError


class PositionMap:
    """Maps absolute char offsets to 1-based (line, col) with AC-15 rules.

    A line break is ``\\r\\n``, lone ``\\n``, or lone ``\\r``. For a ``\\r\\n`` pair,
    the break is attributed to the ``\\n`` position and the ``\\r`` is not counted as
    a column on the preceding line.
    """

    def __init__(self, src: str) -> None:
        self._src = src
        # line_starts[k] = offset where line k+1 begins.
        starts = [0]
        # crlf_r = sorted list of `\r` offsets that are followed by `\n`.
        crlf_r: list[int] = []
        n = len(src)
        i = 0
        while i < n:
            ch = src[i]
            if ch == "\r":
                if i + 1 < n and src[i + 1] == "\n":
                    crlf_r.append(i)
                    starts.append(i + 2)
                    i += 2
                    continue
                starts.append(i + 1)  # lone CR
                i += 1
                continue
            if ch == "\n":
                starts.append(i + 1)
                i += 1
                continue
            i += 1
        self._starts = starts
        self._crlf_r = crlf_r

    def pos(self, offset: int) -> tuple[int, int]:
        starts = self._starts
        li = bisect.bisect_right(starts, offset) - 1
        line_start = starts[li]
        # raw column distance (tab = 1 char, so nothing special needed)
        raw = offset - line_start
        # subtract CRLF `\r` chars in [line_start, offset) — at most one per line
        # (the `\r` sits at the very end of a line), but count generically.
        lo = bisect.bisect_left(self._crlf_r, line_start)
        hi = bisect.bisect_left(self._crlf_r, offset)
        r_in_span = hi - lo
        return li + 1, raw - r_in_span + 1


@dataclass(frozen=True)
class Token:
    kind: str  # "text" | "interp" | "tag"
    value: str  # verbatim text, or stripped inner expr/tag body
    offset: int  # absolute offset of the construct's first char (the '{')
    line: int  # 1-based, from PositionMap
    col: int  # 1-based, from PositionMap


_DELIM = re.compile(
    r"\{\{(?P<interp>.*?)\}\}"
    r"|\{%(?P<tag>.*?)%\}"
    r"|(?P<bad_interp>\{\{)"
    r"|(?P<bad_tag>\{%)",
    re.DOTALL,
)


def tokenize(src: str) -> list[Token]:
    pm = PositionMap(src)
    toks: list[Token] = []
    i = 0
    for m in _DELIM.finditer(src):
        if m.start() > i:
            line, col = pm.pos(i)
            toks.append(Token("text", src[i : m.start()], i, line, col))
        off = m.start()
        line, col = pm.pos(off)
        if m.group("bad_interp") is not None:
            raise TemplateSyntaxError("unterminated '{{'", line, col)
        if m.group("bad_tag") is not None:
            raise TemplateSyntaxError("unterminated '{%'", line, col)
        if m.group("interp") is not None:
            toks.append(Token("interp", m.group("interp").strip(), off, line, col))
        else:
            toks.append(Token("tag", m.group("tag").strip(), off, line, col))
        i = m.end()
    if i < len(src):
        line, col = pm.pos(i)
        toks.append(Token("text", src[i:], i, line, col))
    return toks
