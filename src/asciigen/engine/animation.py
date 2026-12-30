import textwrap
import threading
import time
from contextlib import contextmanager

import numpy as np
import pyfiglet
from PIL import Image, ImageDraw, ImageFont

from asciigen.engine.evaluate import ANSI
from asciigen.engine.ink import descriptors
from asciigen.engine.render import font_file, ratio


class Cancelled(Exception):
    pass


class Control:
    def __init__(self):
        self.used_fallback = False
        self.llm_calls = 0
        self.image_calls = 0
        self.planner_used = False
        self.profile = False
        self.timings = {}
        self.frame_floor = 0
        self.stop = threading.Event()
        self.skip = threading.Event()
        self.deadline = time.monotonic() + 600

    @contextmanager
    def measure(self, name, sync=None):
        if not self.profile:
            yield
            return
        if sync:
            sync()
        start = time.perf_counter()
        try:
            yield
        finally:
            if sync:
                sync()
            self.timings[name] = self.timings.get(name, 0) + time.perf_counter() - start

    def check(self):
        if self.stop.is_set():
            raise Cancelled("Cancelled")
        if time.monotonic() > self.deadline:
            raise TimeoutError("Generation deadline exceeded")


def bold_letters(label, width, height, path):
    """Scale local font outlines to a printable grid, with a gutter between letters."""
    # Reserve at least five columns per glyph. Balance unbroken words across lines.
    capacity = (width + 1) // 6
    if " " not in label:
        count = (len(label) + capacity - 1) // capacity
        capacity = (len(label) + count - 1) // count
    lines = textwrap.wrap(label, width=capacity, break_on_hyphens=False)
    rows = (height + 1) // len(lines) - 1
    if rows < 7:
        # Small windows and very long prompts are more legible as literal text.
        return "\n".join(textwrap.wrap(label, width=width, break_on_hyphens=False))

    longest = max(map(len, lines))
    pitch = min(rows, 64, max(6, int(width * 0.95 + 1) // longest))
    gap = max(1, pitch // 9)
    h = max(7, pitch)
    face = ImageFont.truetype(path or font_file(), 80)
    # A common baseline preserves punctuation and counters like the hole in O.
    chars = set(label.upper()) | {"H"}
    boxes = [face.getbbox(c, stroke_width=2) for c in chars]
    x, y = min(b[0] for b in boxes), min(b[1] for b in boxes)
    size = max(b[2] for b in boxes) - x, max(b[3] for b in boxes) - y
    tiles = {}
    for char in chars:
        tile = Image.new("L", size)
        ImageDraw.Draw(tile).text((-x, -y), char, font=face, stroke_width=2, fill=255)
        tiles[char] = tile.resize((pitch - gap, h), Image.Resampling.LANCZOS)

    grid = Image.new("L", (longest * pitch - gap, (h + 1) * len(lines) - 1))
    for j, line in enumerate(lines):
        left = (longest - len(line)) * pitch // 2
        for i, char in enumerate(line.upper()):
            grid.paste(tiles[char], (left + i * pitch, j * (h + 1)))
    ramp = np.frombuffer(b" .:+#%%@@", dtype="B")
    ink = ramp[np.rint(np.asarray(grid, dtype="f") * (len(ramp) - 1) / 255).astype(int)]
    return "\n".join(row.tobytes().decode("ascii") for row in ink)


def typography(text, width, font="bold", height=120, path=""):
    printable = "".join(c for c in text if c.isprintable())
    label = printable.encode("ascii", "backslashreplace").decode()
    if width < 10 or not label.strip():
        return "\n".join(label[i : i + width] for i in range(0, len(label), width))
    if font == "bold":
        return bold_letters(label, width, height, path)
    try:
        return pyfiglet.figlet_format(label, font=font, width=width).rstrip("\n")
    except pyfiglet.CharNotPrinted:
        return typography(text, min(9, width))


DURATIONS = {"cinematic": 3.8, "quick": 1.1, "instant": 0.0, "extended": 6.3}


def reveal_duration(s):
    return DURATIONS[s.animation] / s.speed if s.speed and s.motion else 0.0


def frame_count(s):
    return (
        {"quick": 12, "extended": 39, "cinematic": 26, "instant": 1}[s.animation]
        if reveal_duration(s)
        else 1
    )


class Formation:
    """Sample tone on one cell grid, then uncover actual final glyphs in place."""

    def __init__(self, image, final, settings):
        rows = ANSI.sub("", final).splitlines() or [""]
        h, w = len(rows), max(1, max(map(len, rows)))
        chars = "".join(row.ljust(w) for row in rows)
        palette = settings.palette
        densities = descriptors(palette, settings.font or font_file(), settings.font_px)[0]
        ramp = [i for i, c in enumerate(palette) if c in " .,:;-+=*oO#%@"]
        if len(ramp) < 3:
            ramp = list(range(len(palette)))
        ramp.sort(key=lambda i: densities[i])
        values = np.linspace(0, 1, 256)
        nearest = np.abs(values[:, None] - densities[ramp]).argmin(axis=1)
        self.ramp = np.frombuffer("".join(palette[ramp[i]] for i in nearest).encode(), dtype="B")
        self.ascii = chars.isascii()
        if self.ascii:
            self.glyphs = np.frombuffer(chars.encode(), dtype="B").reshape(h, w)
            lookup = np.zeros(128, dtype="f")
            for c, d in zip(palette, densities):
                lookup[ord(c)] = d
            ink = lookup[self.glyphs]
        else:
            self.glyphs = np.array(list(chars)).reshape(h, w)
            ink = (self.glyphs != " ").astype("f")
        if image is not None:
            light = (
                np.asarray(image.convert("L").resize((w, h), Image.Resampling.BOX), dtype="f") / 255
            )
            tone = 0.8 * ink + 0.2 * light if self.ascii else light
        else:
            tone = ink
        self.levels = []
        base = Image.fromarray(np.uint8(np.clip(tone, 0, 1) * 255))
        aspect = image.height / image.width if image is not None else h / (w * ratio(settings))
        first = max(1, min(12, w // 4))
        for cols in sorted({min(w, c) for c in (first, 24, 40, 64, 100, 160, w)}):
            coarse = base.resize((cols, max(1, min(h, round(cols * aspect)))), Image.Resampling.BOX)
            self.levels.append(np.asarray(coarse.resize((w, h), Image.Resampling.NEAREST)))
        # Reveal contours ahead of flat interiors. The ordered offsets break
        # up cell boundaries without introducing unrelated characters.
        y, x = np.ogrid[:h, :w]
        edge = np.abs(tone - np.roll(tone, 1, axis=1)) + np.abs(tone - np.roll(tone, 1, axis=0))
        self.threshold = np.clip(
            0.3 + 0.4 * y / max(1, h - 1) + 0.3 * ((x * 5 + y * 3) % 11) / 10 - 0.35 * edge, 0, 1
        )
        self.text = image is None

    def sample(self, t):
        position = min(1, t / 0.86) * (len(self.levels) - 1)
        i = int(position)
        weight = position - i
        level = self.levels[i]
        if weight:
            level = ((1 - weight) * level + weight * self.levels[i + 1]).astype("B")
        approx = self.ramp[level]
        if self.text:
            approx = np.where(self.glyphs == 32, 32, approx).astype("B") if self.ascii else approx
        fraction = np.clip((t - 0.34) / 0.65, 0, 1)
        resolved = self.threshold < fraction
        if self.ascii:
            grid = np.where(resolved, self.glyphs, approx)
            return "\n".join(row.tobytes().decode() for row in grid)
        grid = np.where(resolved, self.glyphs, approx.view("S1").astype("U1"))
        return "\n".join("".join(row) for row in grid)


def frames(im, final, s, control):
    count = frame_count(s)
    formation = None
    for index in range(count):
        control.check()
        if control.skip.is_set():
            return
        if index < control.frame_floor:
            continue
        if index == count - 1:
            yield final
        else:
            if formation is None:
                formation = Formation(im, final, s)
            yield formation.sample(index / (count - 1))


class RevealCache:
    """Reuse the last complete reveal for an identical artwork and frame settings."""

    def __init__(self, limit=1024 * 1024):
        self.limit = limit
        self.key = None
        self.saved = ()

    def play(self, key, image, art, settings, control):
        key = (
            key,
            frame_count(settings),
            settings.palette,
            settings.font or font_file(),
            settings.font_px,
            ratio(settings) if image is None else None,
        )
        if key == self.key:
            for index, frame in enumerate(self.saved):
                control.check()
                if control.skip.is_set():
                    return
                if index >= control.frame_floor:
                    yield frame
            return
        pending = []
        size = 0
        complete = True
        for frame in frames(image, art, settings, control):
            if control.frame_floor > len(pending):
                complete = False
            if size <= self.limit:
                size += len(frame.encode())
                if size <= self.limit:
                    pending.append(frame)
                else:
                    pending.clear()
            yield frame
        if (
            not control.skip.is_set()
            and not control.stop.is_set()
            and complete
            and size <= self.limit
        ):
            self.key = key
            self.saved = tuple(pending)
