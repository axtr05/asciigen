import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from asciigen.config import Settings
from asciigen.engine.animation import Cancelled, Control, frames
from asciigen.engine.evaluate import select_render
from asciigen.engine.ink import atlas, match, rasterize
from asciigen.engine.quality import structural_similarity
from asciigen.engine.render import demo, dimensions, font_file, render


@pytest.mark.parametrize("mirrored,char", [(False, "\\"), (True, "/")])
def test_equal_density_diagonals(mirrored, char):
    stroke = np.eye(8)
    if mirrored:
        stroke = np.fliplr(stroke)
    im = Image.fromarray(np.uint8(np.tile(stroke * 0.7 + 0.23, (4, 8)) * 255))
    palette = " /\\@"
    ids = match(im, 8, 4, palette, font_file(), 16, 3, "none")
    assert np.all(ids == palette.index(char))


@pytest.mark.parametrize("width", [100, 160, 240, 320, 400, 480])
def test_requested_width_and_portrait_height(width):
    im = Image.new("L", (400, 900))
    s = Settings(canvas_width=width, cell_ratio=0.44)
    assert dimensions(im, s) == (width, round(width * 900 / 400 * 0.44))
    assert dimensions(im, s, (73, 40))[1] == 40


def test_hinted_atlas_and_literal_preview():
    font = font_file()
    t = atlas(" /", font, 16)
    assert atlas(" /", font, 16) is t
    assert atlas(" /", font, 12).shape != t.shape
    r = np.asarray(rasterize(" /\n/ ", font, 16))
    h, w = t.shape[1:]
    np.testing.assert_array_equal(r[:h, w:], t[1])


def test_bounded_competition():
    s = Settings(candidates=1, palette=" .#@")
    im = demo()
    first, _ = select_render(im, s, (27, 18))
    assert first == render(im, s, (27, 18))
    calls = []
    art, report = select_render(
        im, s.model_copy(update={"candidates": 4}), (27, 18), lambda: calls.append(1)
    )
    assert len(calls) == 4 and set(art) <= set(" .#@\n") and 1 <= report["candidate"] <= 4
    with pytest.raises(ValidationError):
        Settings(candidates=5)
    control = Control()
    control.stop.set()
    with pytest.raises(Cancelled):
        select_render(im, s, check=control.check)


def test_ssim_and_reveal():
    a = np.arange(256, dtype="f").reshape(16, 16) / 255
    assert structural_similarity(a, a) == pytest.approx(1)
    assert structural_similarity(a, 1 - a) < 0.5
    s = Settings()
    im = demo()
    assert all(frame.isascii() for frame in frames(im, render(im, s, (60, 30)), s, Control()))


def test_cache_respects_explicit_height(tmp_path):
    from asciigen.agent.studio import Studio
    from asciigen.engine.store import Store

    s = Settings(canvas_width=40, canvas_height=20, cell_ratio=0.5)
    studio = Studio(s, Store(tmp_path))
    im = Image.new("RGB", (20, 80))
    a = studio.run("portrait", image=im)
    studio.s.canvas_height = None
    b = studio.run("portrait", image=im)
    assert not b.cache_hit and len(a.art.splitlines()) == 20 and len(b.art.splitlines()) == 80


def test_prompt_budget_excludes_duplicate_clauses():
    from asciigen.agent.planner import fallback, illustration_prompt

    p = fallback("boy").model_copy(
        update={"image_prompt": "Boy, directional rim light, monochrome ink illustration"}
    )
    desc = illustration_prompt(p)
    assert desc.count(p.lighting) == 1 and desc.count(p.style) == 1 and p.background in desc


def test_fitted_matching_isolated_from_original_and_full_grids(tmp_path):
    from asciigen.agent.studio import Studio
    from asciigen.engine.render import demo
    from asciigen.engine.store import Store

    image = demo().convert("RGB")
    s = Settings(cell_ratio=36 / 79, terminal_shading=False)
    studio = Studio(s, Store(tmp_path))

    def fit():
        return studio.run("portrait", image=image, bounds=(79, 36))

    regular = fit()
    s.terminal_shading = True
    enhanced = fit()
    assert enhanced.image_key == regular.image_key and enhanced.art_key != regular.art_key
    assert enhanced.art != regular.art and fit().art == enhanced.art
    assert enhanced.art.isascii() and len(enhanced.art.splitlines()) == 36
    assert all(len(line) == 79 for line in enhanced.art.splitlines())
    assert studio.restore(regular.history_id).art == regular.art
    # The same size explicitly requested as a full export stays on the direct path.
    s.canvas_width = 79
    assert select_render(image, s)[0] == regular.art
    assert not render(Image.new("L", (128, 128)), s, (79, 36)).strip()
