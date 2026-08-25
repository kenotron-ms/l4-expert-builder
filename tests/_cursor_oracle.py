"""Reference (line, col) oracle for cross-checking the shipped ``PositionMap``.

Adapted (test-only, NOT shipped) from ``.ai/hard_parts/slot_1/approach_2/lexer.py``
per the slot_1 SOLUTION: keep Approach 2's live-cursor column math as the
independent reference oracle. The shipped lexer uses Approach 3's lazy
``PositionMap`` (bisect over line starts); this cursor computes the same
1-based (line, col) by walking the source one logical position at a time, so a
disagreement between the two flags a bug in either implementation.

Only the ``Cursor`` position machinery is copied. The spike's ``Tok`` /
``tokenize`` / ``render_textonly`` are intentionally omitted: this module exists
solely to convert an absolute offset into (line, col) for the AC-15 rules
(tab = 1 col; ``\\r\\n`` is one break with the ``\\r`` uncounted; lone ``\\r`` and
lone ``\\n`` each break a line).
"""

from __future__ import annotations


class Cursor:
    """A char-by-char cursor maintaining a live 1-based (line, col) per AC-15."""

    __slots__ = ("col", "i", "line", "n", "src")

    def __init__(self, src: str) -> None:
        self.src = src
        self.n = len(src)
        self.i = 0
        self.line = 1
        self.col = 1

    def eof(self) -> bool:
        """True when the cursor has consumed the whole source."""
        return self.i >= self.n

    def advance(self) -> str:
        """Consume one logical position, updating line/col per AC-15.

        Returns the raw character(s) consumed (two for a ``\\r\\n`` pair).
        """
        ch = self.src[self.i]
        if ch == "\r":
            if self.i + 1 < self.n and self.src[self.i + 1] == "\n":
                # CRLF: one line break, the \r is not counted.
                self.i += 2
                self.line += 1
                self.col = 1
                return "\r\n"
            # Lone CR: line break.
            self.i += 1
            self.line += 1
            self.col = 1
            return "\r"
        if ch == "\n":
            self.i += 1
            self.line += 1
            self.col = 1
            return "\n"
        # Any other character, including tab, advances col by exactly 1.
        self.i += 1
        self.col += 1
        return ch


def pos_at(src: str, offset: int) -> tuple[int, int]:
    """Return the 1-based ``(line, col)`` of ``offset`` in ``src`` via the cursor.

    Walks the source with :class:`Cursor` until the cursor's index reaches
    ``offset``, then reports the live (line, col). This is the independent
    reference used to cross-check the shipped ``PositionMap.pos``.
    """
    cur = Cursor(src)
    while cur.i < offset and not cur.eof():
        before = cur.i
        cur.advance()
        # A CRLF pair advances the index by two; if ``offset`` falls between the
        # \r and the \n, clamp to the pair's start (the anchor is never inside a
        # newline sequence in practice, but keep the oracle total).
        if cur.i > offset and before < offset:
            return cur.line - 1, 1
    return cur.line, cur.col
