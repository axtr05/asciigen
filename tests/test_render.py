import pytest
from PIL import Image

from asciigen.config import Settings
from asciigen.engine.evaluate import ANSI, evaluate
from asciigen.engine.render import demo, render


@pytest.mark.parametrize("mode", ["ascii", "gray", "color", "blocks", "braille"])
def test_sphere(mode):
    s = Settings(mode=mode, cell_ratio=0.5)
    art = render(demo(), s, (60, 20))
    rows = ANSI.sub("", art).splitlines()
    assert len(rows) == 20 and all(len(row) == 40 for row in rows)
    if mode == "ascii":
        assert art.isascii()
        q = evaluate(demo(), art, s, (60, 20))
        assert q["score"] > 0.85 and not q["clipped"] and not q["blank"]


@pytest.mark.parametrize("dither", ["none", "floyd", "ordered"])
def test_black(dither):
    assert not render(Image.new("L", (20, 20)), Settings(dither=dither)).strip()


@pytest.mark.parametrize("mode", ["ascii", "gray", "color", "blocks", "braille"])
def test_chafa(mode):
    import shutil

    if not shutil.which("chafa"):
        pytest.skip("Chafa executable unavailable")
    s = Settings(mode=mode, cell_ratio=0.5, backend="chafa")
    art = render(demo(), s, (50, 20))
    plain = ANSI.sub("", art)
    assert "\x1b" not in plain and len(plain.splitlines()) == 20
    assert all(len(row) == 40 for row in plain.splitlines())
    if mode == "ascii":
        assert plain.isascii()


def test_custom_canvas():
    art = render(demo(), Settings(canvas_width=48, canvas_height=24, cell_ratio=0.5))
    assert len(art.splitlines()) == 24 and len(art.splitlines()[0]) == 48
