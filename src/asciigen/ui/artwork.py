"""Classic shading and clipped, character-only precision rows."""

from functools import lru_cache

import numpy as np
from rich.color import Color
from rich.segment import Segment
from rich.style import Style
from textual.strip import Strip
from textual.widgets import Static

from asciigen.engine.ink import atlas
from asciigen.engine.precision import NEUTRAL_BACKGROUND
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


@lru_cache(maxsize=512)
def terminal_row(packed: bytes, bold: bool):
    return encode_row(packed, bold)


def encode_row(packed, bold):
    """Encode only trusted, validated ASCII cells. Reset once per row."""
    from struct import iter_unpack

    chunks = ["\x1b[1m"] if bold else []
    previous_fg = previous_bg = None
    for code, r, g, b, i, j, k in iter_unpack("7B", packed):
        fg = (r, g, b)
        bg = (i, j, k)
        if fg != previous_fg:
            chunks.append(f"\x1b[38;2;{r};{g};{b}m")
            previous_fg = fg
        if bg != previous_bg:
            chunks.append(f"\x1b[48;2;{i};{j};{k}m")
            previous_bg = bg
        chunks.append(chr(code))
    chunks.append("\x1b[0m")
    return "".join(chunks)


class TrueColorRow(Strip):
    """A one-cell-per-character strip with a compact terminal representation."""

    def __init__(self, packed: bytes, bold: bool):
        self.packed = packed
        self.bold = bold
        super().__init__([Segment(packed[::7].decode("ascii"))], len(packed) // 7)

    def render(self, console):
        # Bound retained input and output even with exceptionally wide terminals.
        encode = terminal_row if self.cell_length <= 1024 else encode_row
        return encode(self.packed, self.bold)

    def crop(self, start, end=None):
        start = max(0, start)
        end = self.cell_length if end is None else min(end, self.cell_length)
        if start == 0 and end == self.cell_length:
            return self
        return TrueColorRow(self.packed[7 * start : 7 * max(start, end)], self.bold)

    def divide(self, cuts):
        strips = []
        start = 0
        for end in cuts:
            if end <= self.cell_length:
                strips.append(self.crop(start, end))
                start = end
        return strips


class Artwork(Static):
    precision = None
    formation: float | None = None
    shift = 0
    shades: dict[str, Segment] | None = None

    def render_lines(self, crop):
        if self.precision is None:
            return super().render_lines(crop)
        data = self.precision.data[crop.y : crop.bottom, crop.x : crop.right]
        if self.formation is not None:
            # Use absolute grid positions for stable reveal ordering while
            # clipping every frame to the same viewport as static artwork.
            y = np.arange(crop.y, crop.y + data.shape[0])[:, None]
            x = np.arange(crop.x, crop.x + data.shape[1])
            threshold = 0.72 * y / max(1, self.precision.spec.height - 1)
            threshold = threshold + 0.28 * ((5 * x + 3 * y) % 11) / 10
            data = data.copy()
            bg = NEUTRAL_BACKGROUND if self.precision.spec.background == "neutral" else 0
            data[threshold >= self.formation] = (32, 0, 0, 0, bg, bg, bg)
        bold = self.precision.spec.style == "ascii"
        if not self.app.is_headless and self.app.console.color_system == "truecolor":
            return [TrueColorRow(row.tobytes(), bold) for row in data]
        # Preserve styled segments for screenshots and Rich's color downsampling.
        return [
            Strip(
                [
                    Segment(
                        chr(c),
                        Style(
                            color=Color.from_rgb(r, g, b),
                            bgcolor=Color.from_rgb(i, j, k),
                            bold=bold,
                        ),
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
