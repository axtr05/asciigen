import asyncio
import re
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from PIL import Image
from textual.widgets import Input

from asciigen.agent.studio import Studio, local_path, read_image
from asciigen.cli import main
from asciigen.config import Settings
from asciigen.engine import precision, store
from asciigen.engine.animation import Cancelled, Control
from asciigen.engine.grid_export import canvas_size, export, raster
from asciigen.engine.precision import Grid, convert, dimensions
from asciigen.engine.render import demo
from asciigen.ui.app import StudioApp
from asciigen.ui.importer import Importer


@pytest.mark.parametrize(
    ("style", "background", "mode"),
    [
        (style, background, mode)
        for style, background in (
            ("ascii", "black"),
            ("ascii", "neutral"),
            ("photographic", "black"),
        )
        for mode in ("rgb", "gray")
    ],
)
def test_parallel_strips_match_serial(settings, monkeypatch, style, background, mode):
    image = demo().resize((71, 65))
    spec = precision.PrecisionOptions(
        style=style, background=background, mode=mode, resolution=173
    ).grid(image, settings)
    monkeypatch.setattr(precision, "strip_workers", lambda *_: 1)
    expected = convert(image, settings, spec)
    monkeypatch.setattr(precision, "strip_workers", lambda *_: 4)
    result = convert(image, settings, spec)
    assert result.data.tobytes() == expected.data.tobytes()
    assert not result.data.flags.writeable


def test_parallel_cancellation_stops_publishing_progress(settings, monkeypatch):
    image = demo().resize((71, 65))
    spec = precision.PrecisionOptions(resolution=173).grid(image, settings)
    monkeypatch.setattr(precision, "strip_workers", lambda *_: 4)
    control = Control()
    reports = []

    def cancel(message):
        reports.append(message)
        control.stop.set()

    with pytest.raises(Cancelled):
        convert(image, settings, spec, check=control.check, progress=cancel)
    assert len(reports) == 1


@pytest.fixture
def settings():
    return Settings(cell_ratio=0.5)


def test_file_input(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for fmt in ("png", "jpeg", "webp", "tiff", "bmp", "gif"):
        path = tmp_path / ("a  picture." + fmt)
        Image.new("RGB", (20, 17), "red").save(path)
        before = path.read_bytes()
        for value in (path.as_uri(), '"' + str(path) + '"', path.name):
            assert read_image(local_path(value)).size == (20, 17)
        assert path.read_bytes() == before
    alpha = Image.new("RGBA", (10, 20), (150, 20, 10, 0))
    alpha.putpixel((0, 0), (100, 200, 0, 128))
    alpha.save("alpha.png")
    im = read_image("alpha.png")
    assert im.getpixel((0, 0)) == (50, 100, 0) and im.getpixel((1, 1)) == (0, 0, 0)
    exif = Image.Exif()
    exif[274] = 6
    im.save("rot.jpg", exif=exif)
    assert read_image("rot.jpg").size == (20, 10)
    im.save("multi.gif", save_all=True, append_images=[Image.new("RGB", im.size, "red")])
    with pytest.raises(ValueError, match="static"):
        read_image("multi.gif")
    with pytest.raises(FileNotFoundError):
        read_image("missing")
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="Corrupt"):
        read_image(path)
    with path.open("wb") as stream:
        stream.truncate(129 * 2**20)
    with pytest.raises(ValueError, match="128 MiB"):
        read_image(path)


def test_grid_geometry_and_cancellation(settings):
    im = demo()
    spec = dimensions(im, settings, "rgb", "maximum")
    assert spec.size == (3840, 1920)
    assert dimensions(im, settings, "rgb", 4000).size == (4000, 2000)
    with pytest.raises(ValueError):
        dimensions(im, settings, "rgb", 4096)
    tall = im.resize((64, 1024))
    spec = dimensions(tall, settings, "gray", "maximum")
    assert spec.height == 8 * spec.width and spec.width * spec.height <= 8_000_000
    control = Control()
    with pytest.raises(Cancelled):
        convert(
            im,
            settings,
            dimensions(im, settings, "rgb", 240),
            control.check,
            lambda _: control.stop.set(),
        )


def test_character_color_and_exports(tmp_path, settings):
    im = Image.new("RGB", (96, 64), "#f05012")
    im.paste("#30d0ef", (0, 0, 48, 64))
    spec = dimensions(im, settings, "rgb", 48, style="photographic")
    grid = convert(im, settings, spec)
    assert grid.data.shape == (16, 48, 7)
    assert all(32 <= ord(c) <= 126 for c in grid.text().replace("\n", ""))
    assert not grid.data.flags.writeable
    assert np.all(np.any(grid.data[:, :, 1:4] != grid.data[:, :, 4:], axis=2))
    # Flat colored surfaces must not acquire opposite-polarity red/blue ink.
    stroke = grid.data[0, 0, 1:4].astype(int) - grid.data[0, 0, 4:]
    assert stroke.min() >= 0 or stroke.max() <= 0
    gray = convert(im, settings, dimensions(im, settings, "gray", 48))
    assert np.array_equal(gray.data[:, :, 1::3], gray.data[:, :, 3::3])
    assert np.array_equal(gray.data[:, :, 2::3], gray.data[:, :, 3::3])
    assert np.abs(np.array(raster(grid, settings).resize(im.size), float) - np.array(im)).mean() < 8
    assert canvas_size(spec, "8k") == (7680, 4320)
    for ext in ("png", "html", "svg", "txt", "ansi"):
        path = export(
            tmp_path / ("example." + ext), grid, settings, "320x200" if ext == "png" else ""
        )
        with pytest.raises(FileExistsError):
            export(path, gray, settings)
        if ext == "png":
            png = Image.open(path)
            assert png.size == (320, 200) and png.getpixel((0, 0)) == (0, 0, 0)
            assert len(png.getcolors(100000)) > 2
        elif ext == "svg":
            root = ET.parse(path)
            assert "".join(root.getroot().itertext()).replace("\n", "") == grid.text().replace(
                "\n", ""
            )
        elif ext == "html":
            assert path.read_text().count("<span") == 48 * 16
        else:
            assert re.sub(r"\x1b\[[0-9;]+m", "", path.read_text()) == grid.text() + "\n"
    with pytest.raises(ValueError):
        export(tmp_path / "a.png", grid, settings, "99999x99999")

    def cancel():
        if (tmp_path / "b.png").exists():
            raise Cancelled()

    with pytest.raises(Cancelled):
        export(tmp_path / "b.png", grid, settings, check=cancel)
    assert not (tmp_path / "b.png").exists()


def test_shape_recognition_and_color_polarity(settings):
    from asciigen.engine.ink import atlas
    from asciigen.engine.render import font_file

    # Two opposite strokes have essentially identical density, but their shapes differ.
    masks = atlas("/" + chr(92), font_file(), settings.font_px)
    im = Image.fromarray(np.hstack(masks)).convert("RGB")
    grid = convert(im, settings, dimensions(im, settings, "rgb", 2))
    assert grid.text() == "/" + chr(92)
    im = Image.new("RGB", (40, 40), (151, 125, 112))
    grid = convert(im, settings, dimensions(im, settings, "rgb", 10, style="photographic"))
    delta = grid.data[:, :, 1:4].astype(int) - grid.data[:, :, 4:]
    assert np.all(delta < 0) or np.all(delta > 0)


def test_history_restart_and_integrity(tmp_path, settings):
    studio = Studio(settings, store.Store(tmp_path))
    im = demo()
    spec = dimensions(im, settings, "gray", 128)
    first, second = [
        studio.precision(im, spec, Control(), lambda _: None, (80, 24)) for _ in range(2)
    ]
    assert not first.cache_hit and second.cache_hit
    assert first.preview.spec.size == (48, 24)
    studio.remember(first)
    studio.remember(second)
    studio.store.delete_history([first.history_id])
    restarted = Studio(settings, store.Store(tmp_path))
    with pytest.raises(ValueError):
        restarted.restore(first.history_id)
    restored = restarted.restore(second.history_id)
    assert np.array_equal(first.master.data, restored.master.data)
    data = first.master.data.tobytes()
    assert Grid.unpack(spec, data[1:]) is None
    restarted.store.put(first.art_key, b"\x1b" + data[1:])
    with pytest.raises(ValueError):
        restarted.restore(second.history_id)


def test_offline_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    demo().save("test.png")
    args = [
        "--offline",
        "--image",
        "test.png",
        "--precision",
        "gray",
        "--columns",
        "700",
        "--output",
        "test.txt",
    ]
    assert main(args) == 0
    assert len((tmp_path / "test.txt").read_text().splitlines()[0]) == 700
    assert main(args) == 1
    assert main(["--precision", "rgb"]) == 1


async def until(predicate):
    async with asyncio.timeout(6):
        while not predicate():
            await asyncio.sleep(0.02)


def test_keyboard_import_and_resize(tmp_path, settings, monkeypatch):
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Offline test",))
    monkeypatch.setattr(store, "ROOT", tmp_path)
    image = tmp_path / "local  file.png"
    demo().save(image)

    async def run():
        studio = Studio(settings, store.Store(tmp_path))
        app = StudioApp(studio)
        async with app.run_test(size=(80, 24)) as pilot:
            box = app.query_one(Input)
            box.value = "/image"
            await pilot.press("enter")
            assert isinstance(app.screen, Importer)
            app.screen.query_one(Input).value = str(image)
            await pilot.press("enter")
            await until(lambda: app.screen.spec is not None)
            await pilot.press("escape")
            assert not app.busy and app.result is None
            box.value = f'/image "{image}"'
            await pilot.press("enter")
            await until(lambda: app.screen.spec is not None)
            await pilot.press("right", "down", "down", "left", "1", "8", "0", "enter")
            await until(lambda: not app.busy and app.result is not None)
            result = app.result
            assert result.master.spec.mode == "gray"
            assert result.master.spec.size == (180, 90)
            initial = result.master.data.tobytes()
            box.value = "keep this draft"
            await pilot.press("f11", "f8")
            await until(lambda: result.preview is None)
            await pilot.pause()
            viewport = app.query_one("#viewport")
            viewport.scroll_to(x=79, y=23, animate=False)
            await pilot.pause()
            strips = app.screen._compositor.render_strips()
            assert strips[0].text[:70] == result.art.splitlines()[23][79:149]
            await pilot.press("f8")
            for i in [*range(12), *reversed(range(12))]:
                await pilot.resize_terminal(80 + i * 2, 24 + i)
            await until(lambda: result.preview is not None and result.preview.spec.size == (46, 23))
            await pilot.press("escape")
            await until(lambda: result.preview.spec.size == (40, 20))
            assert box.value == "keep this draft"
            assert initial == result.master.data.tobytes()
            await app.interact("/save png 640x360")
            await until(lambda: not app.busy)
            with Image.open(next((tmp_path / "outputs").glob("*.png"))) as png:
                assert png.size == (640, 360)
            await app.interact("/save max")
            await until(lambda: not app.busy)
            saved = next((tmp_path / "outputs").glob("*.txt"))
            assert saved.read_text() == result.art + "\n"
            await app.interact("/columns 260")
            await until(lambda: not app.busy)
            assert app.result.master.spec.size == (260, 130)
            await app.interact("/back")
            assert app.result.master.data.tobytes() == initial
            previous = app.result
            await pilot.press("f3", "down", "enter")
            await until(lambda: app.result is not previous)
            assert app.result.master.data.tobytes() == initial
            await pilot.press("f3", "ctrl+a", "ctrl+d", "y", "escape")
            assert not studio.store.history() and saved.exists()

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["rgb", "gray"])
def test_strokes_versus_photo_and_09a_restore(tmp_path, settings, mode):
    from asciigen.engine.grid_export import lines
    from asciigen.engine.precision import Spec

    im = demo()
    studio = Studio(settings, store.Store(tmp_path))
    spec = dimensions(im, settings, mode, 80)
    assert spec.style == "ascii"
    photo = spec.model_copy(update={"style": "photographic"})
    ink = studio.precision(im, spec, Control(), lambda _: None)
    old = studio.precision(im, photo, Control(), lambda _: None)
    assert ink.art_key != old.art_key
    assert ink.image_key == old.image_key
    assert not ink.master.data[:, :, 4:].any()
    assert np.unique(ink.master.data[:, :, 0]).size > 20
    assert np.ptp(ink.master.data[:, :, 1]) > 100
    assert old.master.data[:, :, 4:].any()
    for grid in (ink.master, old.master):
        empty = grid.data.copy()
        empty[:, :, 0] = 32
        blank = raster(Grid(grid.spec, empty), settings)
        assert (blank.getbbox() is None) == (grid is ink.master)
        assert re.sub(r"\x1b\[[0-9;]+m", "", "".join(lines(grid, "ansi"))) == grid.text() + "\n"
    # Simulate a pre-style history entry with no new metadata.
    classic = photo.model_dump(exclude={"style", "source_aspect"})
    assert Spec.model_validate(classic).style == "photographic"
    idx = studio.store.record(
        "legacy import",
        0,
        old.image_key,
        old.art_key,
        {"precision": classic, "settings": settings.model_dump()},
    )
    restored = studio.restore(idx)
    assert restored.master.spec.style == "photographic"
    assert restored.master.data.tobytes() == old.master.data.tobytes()


def test_exact_square_raster_despite_row_rounding(settings):
    im = demo()
    spec = dimensions(im, settings, "rgb", 31)
    assert spec.size == (31, 16)
    assert canvas_size(spec, "") == (310, 310)
    grid = convert(im, settings, spec)
    assert raster(grid, settings).size == (310, 310)


def test_bicubic_png_strips_match_continuous_filtering(settings, monkeypatch):
    from asciigen.engine import grid_export
    from asciigen.engine.precision import Spec

    # Two output strip edges fall within the cubic filter's support of a
    # source cell boundary. Background-only cells isolate the strip sampler.
    monkeypatch.setattr(
        grid_export, "font_masks", lambda *_: np.zeros((95, 22, 10), dtype=np.uint8)
    )
    spec = Spec(width=101, height=100, aspect=0.5, source_aspect=1011 / 2201, mode="rgb")
    cells = np.zeros((100, 101, 7), dtype=np.uint8)
    cells[:, :, 0] = ord(" ")
    colors = np.array([[10, 240, 10], [220, 20, 160]], dtype=np.uint8)
    rows = np.tile(colors, (50, 1))
    cells[:, :, 4:] = rows[:, None, :]
    reference = Image.fromarray(np.broadcast_to(rows.repeat(22, axis=0)[:, None], (2200, 1010, 3)))
    actual = raster(Grid(spec, cells), settings, "1011x2201")
    expected = reference.resize(actual.size, Image.Resampling.BICUBIC)
    # Pillow's fractional crop coordinates can differ by one RGB code value.
    assert np.abs(np.asarray(actual, dtype=np.int16) - np.asarray(expected)).max() <= 1


def test_revised_ink_and_native_export(settings, tmp_path):
    from asciigen.engine.grid_export import artwork_size, export_notice, font_masks

    im = Image.new("RGB", (96, 96), (95, 60, 42))
    spec = dimensions(im, settings, "rgb", 48)
    assert spec.ink_revision == 2
    grid = convert(im, settings, spec)
    baseline = convert(im, settings, spec.model_copy(update={"ink_revision": 1}))
    assert not grid.data[:, :, 4:].any()
    ablated = grid.data.copy()
    ablated[:, :, 0] = 32
    assert raster(Grid(spec, ablated), settings, "125x125").getbbox() is None
    assert raster(grid, settings, "120x120").convert("L").resize((1, 1)).getpixel((0, 0)) > (
        raster(baseline, settings, "120x120").convert("L").resize((1, 1)).getpixel((0, 0))
    )

    _, cell_height, cell_width = font_masks(spec, settings).shape
    size = canvas_size(spec, "native", settings)
    assert size[0] == size[1]
    assert size[0] >= spec.width * cell_width and size[1] >= spec.height * cell_height
    output = export(tmp_path / "native.png", grid, settings, "native")
    with Image.open(output) as saved:
        assert saved.size == size
        saved.verify()
    large = dimensions(im, settings, "rgb", "maximum")
    notice = export_notice(large, settings, "png", "8k")
    assert "1.1×" in notice and "px/cell · fine glyphs may merge" in notice
    assert "no-wrap viewer" in export_notice(large, settings, "ansi")
    assert artwork_size(large, 7680, 4320) == (4320, 4320)
    with pytest.raises(ValueError, match="Native PNG needs"):
        canvas_size(large, "native", settings)


def test_09b_ascii_metadata_preserves_matching_and_cache(tmp_path, settings):
    from asciigen.engine.precision import Spec, fitted

    image = demo()
    spec = dimensions(image, settings, "rgb", 120)
    old_spec = Spec.model_validate(spec.model_dump(exclude={"ink_revision"}))
    studio = Studio(settings, store.Store(tmp_path))
    original = studio.precision(image, old_spec, Control(), lambda _: None)
    revised = studio.precision(image, spec, Control(), lambda _: None)
    assert old_spec.ink_revision == 1
    assert old_spec.style == spec.style == "ascii"
    assert original.art_key != revised.art_key and original.image_key == revised.image_key
    assert not np.array_equal(original.master.data, revised.master.data)
    studio.remember(original)
    restored = studio.restore(original.history_id)
    assert restored.master.spec.ink_revision == 1
    assert np.array_equal(restored.master.data, original.master.data)
    preview = fitted(image, settings, restored.master, (40, 24), lambda: None)
    assert preview.spec.ink_revision == 1


@pytest.mark.parametrize("mode", ["rgb", "gray"])
def test_neutral_strokes_preserve_uniform_background_and_history(mode, settings, tmp_path):
    from asciigen.engine.grid_export import lines
    from asciigen.engine.precision import NEUTRAL_BACKGROUND, fitted

    im = demo()
    spec = dimensions(im, settings, mode, 96, background="neutral")
    studio = Studio(settings, store.Store(tmp_path))
    result = studio.precision(im, spec, Control(), lambda _: None)
    grid = result.master
    assert grid.text().isascii()
    assert np.all(grid.data[:, :, 4:] == NEUTRAL_BACKGROUND)
    data = grid.data.copy()
    data[:, :, 0] = 32
    for size in ("native", "200x100"):
        blank = raster(Grid(spec, data), settings, size)
        assert blank.getextrema() == ((NEUTRAL_BACKGROUND, NEUTRAL_BACKGROUND),) * 3
    ansi = "".join(lines(grid, "ansi"))
    assert set(re.findall(r"48;2;([\d;]+)m", ansi)) == {"128;128;128"}
    assert re.sub(r"\x1b\[[0-9;]+m", "", ansi) == grid.text() + "\n"
    if mode == "gray":
        assert np.all(grid.data[:, :, 1:2] == grid.data[:, :, 2:4])
    studio.remember(result)
    restored = studio.restore(result.history_id)
    assert restored.master.spec.background == "neutral"
    assert (
        fitted(im, settings, restored.master, (55, 24), lambda: None).spec.background == "neutral"
    )
