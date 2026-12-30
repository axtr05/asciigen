"""Monochrome screen styling from the glyphs alone, independent of image pixels."""

from functools import lru_cache

from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widgets import Static

from asciigen.engine.ink import atlas
from asciigen.engine.quality import PRINTABLE


@lru_cache(maxsize=8)
def ink_styles(path, size):
    coverage = atlas(PRINTABLE, path, size).mean((1, 2))
    peak = max(1, coverage.max())
    styles = {}
    for char, ink in zip(PRINTABLE, coverage):
        # Quantize to limit terminal style changes. Dense glyphs get a lighter
        # background to compensate for blank scanlines above and below the ink.
        level = round(ink / peak * 16) / 16
        fg = round(42 + 210 * min(1, level * 1.15))
        bg = round(16 + 113 * level**1.15)
        style = Style(color=Color.from_rgb(fg, fg, fg), bgcolor=Color.from_rgb(bg, bg, bg))
        styles[char] = Segment(char, style)
    return styles


@lru_cache(maxsize=2)
def margin_shift(final: str, width: int) -> int:
    """Balance only columns blank across the entire final ASCII grid."""
    rows = final.splitlines()
    if not rows or any(len(row) != width for row in rows):
        return 0
    left = min(len(row) - len(row.lstrip(" ")) for row in rows)
    right = min(len(row) - len(row.rstrip(" ")) for row in rows)
    return int((right - left) / 2)


class Artwork(Static):
    precision = None
    shift = 0
    shades: dict[str, Segment] | None = None

    def render_lines(self, crop):
        if self.precision is None:
            return super().render_lines(crop)
        # Work only on Textual's visible rectangle. No off-screen Rich spans
        # or scroll-dependent entries in the ordinary full-line cache.
        data = self.precision.data[crop.y : crop.bottom, crop.x : crop.right]
        return [
            Strip(
                [
                    Segment(
                        chr(c),
                        Style(color=Color.from_rgb(r, g, b), bgcolor=Color.from_rgb(i, j, k)),
                    )
                    for c, r, g, b, i, j, k in row.tolist()
                ],
                len(row),
            )
            for row in data
        ]

    def render_line(self, y: int) -> Strip:
        line = super().render_line(y)
        # Use one translation for the whole reveal, including live scanlines.
        # The stored text and the scrollable full-resolution view stay intact.
        if self.shift:
            pad = Strip.blank(abs(self.shift), self.rich_style)
            if self.shift > 0:
                line = Strip.join([pad, line.crop(0, line.cell_length - self.shift)])
            else:
                line = Strip.join([line.crop(-self.shift), pad])
        if self.shades is None:
            return line
        # Preserve the exact text, including leading and trailing spaces.
        shaded = Strip([self.shades[c] for c in line.text], line.cell_length).simplify()
        if any(segment.style and segment.style.dim for segment in line):
            shaded = shaded.apply_style(Style(dim=True))
        return shaded
