import asyncio
import subprocess
import threading
from unittest.mock import Mock

import pytest
from textual.widgets import Input, OptionList

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine import store
from asciigen.engine.render import demo, dimensions
from asciigen.ui import local
from asciigen.ui.app import StudioApp


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr("asciigen.ui.app.inventory", lambda _: ("Offline fixture",))
    return Studio(Settings(speed=0, seed=187, cell_ratio=0.5, candidates=1), store.Store(tmp_path))


async def until(predicate):
    async with asyncio.timeout(6):
        while not predicate():
            await asyncio.sleep(0.02)


def screen(app):
    return [row.text for row in app.screen._compositor.render_strips()]


def test_layout_resize_and_scroll(studio):
    async def run():
        app = StudioApp(studio)
        async with app.run_test(size=(80, 24)) as p:
            box = app.query_one(Input)
            assert box.has_focus
            box.value = "unsubmitted draft"
            await p.resize_terminal(100, 30)
            app.start("sphere", demo())
            await until(lambda: not app.busy)
            original = app.original_art
            viewport = app.query_one("#viewport")
            for w, h in [(80, 24), (100, 30), (120, 40), (160, 50), (200, 60), (280, 90)]:
                await p.resize_terminal(w, h)
                height = h - 4
                expected = dimensions(app.result.image, studio.s, (w, height))
                await until(lambda: app.grid == "%d×%d" % expected)
                await p.pause()
                assert app.bounds() == (w, height)
                assert box.region.bottom == h - 1 and box.has_focus
                assert box.value == "unsubmitted draft"
                assert not viewport.max_scroll_x and not viewport.max_scroll_y
                region = app.query_one("#art").region
                assert region.width == expected[0] and region.height == expected[1]
                assert abs(region.x * 2 + region.width - w) <= 1
                rows = screen(app)
                assert [
                    row[region.x : region.right] for row in rows[region.y : region.bottom]
                ] == app.result.art.splitlines()
            await p.press("f11")
            await p.resize_terminal(80, 24)
            await until(lambda: app.grid == "46×23")
            assert viewport.has_focus and not box.display
            await p.press("f8")
            await until(lambda: app.grid == "240×120")
            await p.press("right", "down", "pagedown")
            await p.pause(0.25)
            assert viewport.scroll_x > 0 and viewport.scroll_y > 0
            viewport.scroll_end(x_axis=True, animate=False)
            await p.pause()
            assert screen(app)[21][:79] == app.result.art.splitlines()[-1][-79:]
            assert app.original_art == original
            await p.press("f8", "escape")
            await until(lambda: app.grid == "40×20")
            assert box.has_focus and box.value == "unsubmitted draft"

    asyncio.run(run())


def test_keyboard_conversation(studio):
    async def run():
        app = StudioApp(studio)
        async with app.run_test(size=(80, 24)) as p:
            box = app.query_one(Input)
            box.value = "/animat"
            await p.pause()
            assert "/animation" in screen(app)[-1]
            await p.press("right")
            assert box.value == "/animation"
            for prompt in ["ONE", "TWO"]:
                box.value = "/text " + prompt
                await p.press("enter")
                await until(lambda: not app.busy)
                assert app.result.prompt == prompt
            box.value = "next scene"
            await p.press("ctrl+p", "ctrl+p")
            assert box.value == "ONE"
            await p.press("ctrl+n", "ctrl+n")
            assert box.value == "next scene"
            await p.press("f2")
            assert all("/text " + name in "\n".join(screen(app)) for name in ("ONE", "TWO"))
            await p.press("f3", "down")
            await p.resize_terminal(120, 40)
            assert app.query_one(OptionList).highlighted == 1
            await p.press("enter")
            assert app.result.prompt == "ONE" and box.has_focus
            await p.press("f4")
            assert app.result.prompt == "TWO"
            await p.press("f1", "pagedown", "f6")
            assert not app.panel and box.has_focus and box.value == "next scene"
            await app.interact("/back")
            assert app.result.prompt == "ONE"
            await app.interact("/new")
            assert not app.result and len(studio.store.history()) == 2

    asyncio.run(run())


def test_active_resize_and_draft(studio, monkeypatch):
    original = Studio.run
    ready = threading.Event()

    def delayed(self, *args, **kwargs):
        kwargs["log"]("Planning")
        assert ready.wait(4)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Studio, "run", delayed)
    studio.s.speed = 1

    async def run():
        app = StudioApp(studio)
        async with app.run_test(size=(120, 40)) as p:
            app.start("sphere", demo())
            await until(lambda: app.state == "Designing composition")
            box = app.query_one(Input)
            box.value = "/text later"
            await p.press("enter")
            await p.resize_terminal(80, 24)
            ready.set()
            await until(lambda: app.revealing)
            await p.pause(0.2)
            origin = app.query_one("#art").region
            await p.pause(0.3)
            assert origin == app.query_one("#art").region
            await p.press("ctrl+k")
            await until(lambda: app.grid == "40×20" and not app.busy)
            assert box.value == "/text later" and box.has_focus
            assert app.original_art == studio.restore(app.result.history_id).art

    asyncio.run(run())


def test_static_copy_export_and_failures(studio, monkeypatch, tmp_path):
    monkeypatch.setattr(local, "WINDOWS", False)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-test")
    monkeypatch.setattr(local.shutil, "which", lambda _: "wl-copy")
    send = Mock()

    async def run():
        app = StudioApp(studio)
        async with app.run_test() as p:
            await app.interact("/text ORBIT")
            await until(lambda: not app.busy)
            plain = "  A  \n B   "
            app.result.art = "\x1b[31m" + plain + "\x1b[0m"
            await app.command("animate", "")
            app.live_tick()
            monkeypatch.setattr(subprocess, "run", send)
            await p.press("ctrl+y")
            assert send.call_args.kwargs["input"] == plain.encode()
            send.side_effect = OSError("clipboard")
            await app.command("copy", "")
            assert "failed" in app.state
            monkeypatch.delenv("WAYLAND_DISPLAY")
            terminal = Mock()
            monkeypatch.setattr(app, "copy_to_clipboard", terminal)
            await app.command("copy", "")
            terminal.assert_called_once_with(plain)
            assert "unconfirmed" in app.state
            app.result.art = plain
            await p.press("ctrl+s")
            assert (
                next((tmp_path / "outputs").glob("*.txt")).read_bytes() == (plain + "\n").encode()
            )
            monkeypatch.setattr(studio.store, "export", Mock(side_effect=OSError("disk full")))
            await p.press("ctrl+s")
            assert "Save failed" in app.state

    asyncio.run(run())


@pytest.mark.parametrize("exit_key", ["ctrl+c", "/exit"])
def test_exit_cleanup(studio, exit_key):
    async def run():
        app = StudioApp(studio)
        async with app.run_test() as p:
            if exit_key == "/exit":
                await app.interact(exit_key)
            else:
                await p.press(exit_key)
            await until(lambda: not app.is_running)
        assert studio.slot.closed and app.control.stop.is_set()

    asyncio.run(run())


def test_export_original_and_master_after_resize(studio, tmp_path):
    from asciigen.engine.evaluate import select_render

    studio.s = Settings(cell_ratio=0.44)
    image = demo().convert("RGB")
    master, _ = select_render(image, Settings(cell_ratio=0.44, canvas_width=480))
    studio.s.motion = False

    async def run():
        app = StudioApp(studio)
        async with app.run_test(size=(160, 76)) as p:
            app.start("sphere", image)
            await until(lambda: not app.busy)
            original = app.result.art
            assert original.splitlines()[0] and len(original.splitlines()[0]) == 160
            await p.resize_terminal(80, 24)
            await until(lambda: app.grid.endswith("×20"))
            await app.interact("/save original")
            await app.interact("/save max")
            files = {path.read_bytes() for path in (tmp_path / "outputs").glob("*.txt")}
            assert files == {(grid + "\n").encode() for grid in (original, master)}

    asyncio.run(run())


def test_inventory_unavailable(monkeypatch):
    monkeypatch.setattr(local, "local_model", Mock(side_effect=LookupError))
    monkeypatch.setattr(local, "find_spec", lambda name: None)
    monkeypatch.setattr(local, "gpu_status", Mock(side_effect=OSError))
    planner, model, gpu = local.inventory(Settings())
    assert "fallback" in planner and "Missing torch" in model and "unavailable" in gpu


def test_cell_geometry(monkeypatch):
    import struct

    from asciigen.engine import render

    monkeypatch.setattr(
        render, "terminal_geometry", lambda *_: struct.pack("HHHH", 40, 120, 960, 800)
    )
    assert render.ratio(Settings()) == 0.4
    assert render.ratio(Settings(cell_ratio=0.55)) == 0.55
    monkeypatch.setattr(render, "terminal_geometry", lambda *_: bytes(8))
    assert 0.2 < render.ratio(Settings()) < 1


def test_screen_shading_preserves_characters_and_static_copy(studio, monkeypatch):
    async def run():
        app = StudioApp(studio)
        async with app.run_test(size=(120, 40)) as pilot:
            app.start("sphere", demo())
            await until(lambda: not app.busy)
            await pilot.pause()
            canvas = app.query_one("#art")
            assert app.bounds() == (120, 36)
            art = app.result.art
            row = canvas.render_line(18)
            assert row.text == art.splitlines()[18]
            assert len({seg.style.bgcolor for seg in row}) > 2
            assert (
                canvas.shades["@"].style.bgcolor.triplet.red
                > canvas.shades[" "].style.bgcolor.triplet.red
            )
            await app.command("animate", "")
            app.live_tick()
            monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
            monkeypatch.setattr(local, "WINDOWS", False)
            send = Mock()
            monkeypatch.setattr(app, "copy_to_clipboard", send)
            await app.action_copy()
            send.assert_called_once_with(art)
            await app.command("pause", "")
            studio.s.terminal_shading = False
            app.show_art(art)
            assert canvas.shades is None
            assert app.result.art == art

    asyncio.run(run())


def test_history_keyboard_deletion_and_navigation(studio):
    async def run():
        app = StudioApp(studio)
        db = studio.store
        async with app.run_test(size=(80, 24)) as p:
            for prompt in ("FIRST", "SECOND", "THIRD"):
                await app.interact("/text " + prompt)
                await until(lambda: not app.busy)
            first, second, third = reversed([row[0] for row in db.history()])
            box = app.query_one(Input)
            box.value = "draft"
            await p.press("ctrl+a", "ctrl+d", "y", "n")
            assert len(db.history()) == 3 and not app.panel
            box.value = "draft"

            await p.press("f3", "down", "space", "space", "ctrl+d")
            assert app.history_pending == (second,)
            assert "Delete 1 history entry?" in "\n".join(screen(app))
            assert "Y confirm" in screen(app)[-1]
            await p.press("enter", "N")
            assert app.panel == "history" and not app.history_pending and len(db.history()) == 3

            await p.press("space", "up", "space", "ctrl+d", "escape")
            assert app.panel == "history" and len(db.history()) == 3
            assert app.history_marks == {second, third}
            await p.press("ctrl+d", "Y")
            assert [row[0] for row in db.history()] == [first]
            assert app.result.prompt == "THIRD" and app.result.history_id is None
            assert app.last_id == first and app.trail == [first]
            await p.press("escape")
            with pytest.raises(ValueError, match="Unknown history ID"):
                await app.command("history", str(second))
            await app.interact("/back")
            assert app.result.history_id == first
            await p.press("f4")
            assert app.result.history_id == first and box.value == "draft"
            await p.press("ctrl+p")
            assert box.value == "FIRST"
            await p.press("f3", "ctrl+a")
            assert app.history_marks == {first}
            await p.press("enter")
            assert app.result.history_id == first and box.has_focus

    asyncio.run(run())


def test_history_clear_confirms_all_entries_and_persists(studio, tmp_path):
    async def run():
        db = studio.store
        db.put("shared", "art")
        db.put("source", demo())
        db.pref("example", {"value": 1})
        export = db.export("art")
        ids = [db.record("example", 7, "source", "shared", {"plan": None}) for _ in range(101)]
        app = StudioApp(studio)
        async with app.run_test(size=(80, 24)) as p:
            await p.press("f3", "ctrl+a")
            assert app.history_marks == set(ids)
            await p.press("escape")
            await app.interact("/history clear")
            assert set(app.history_pending) == set(ids)
            await p.press("n")
            assert len(db.history(limit=-1)) == 101
            await p.press("escape")
            await app.interact("/history clear")
            await p.press("y")
            assert app.panel == "history" and not app.history_rows
            assert "Deleted 101" in "\n".join(screen(app))
            await p.press("ctrl+d", "y", "escape")
        reopened = store.Store(tmp_path)
        assert not reopened.history()
        with pytest.raises(ValueError, match="Unknown history ID"):
            reopened.recall(ids[-1])
        with reopened.db() as c:
            assert c.execute("SELECT COUNT(*) FROM context").fetchone() == (0,)
            assert c.execute("SELECT COUNT(*) FROM exports").fetchone() == (1,)
        assert reopened.get("shared") == "art"
        assert reopened.get("source").size == demo().size
        assert reopened.pref("example") == {"value": 1} and export.read_text() == "art\n"
        assert reopened.record("new", 7, "source", "shared") > ids[-1]

    asyncio.run(run())


def test_delete_history_upgrades_existing_ids_and_preserves_shared_records(tmp_path):
    import sqlite3

    with sqlite3.connect(tmp_path / "studio.sqlite3") as c:
        c.executescript("""
            CREATE TABLE history (id INTEGER PRIMARY KEY, prompt TEXT, seed INTEGER,
                                  image TEXT, art TEXT, at REAL);
            INSERT INTO history VALUES (1,'keep',1,'image','art',0), (9,'delete',1,'image','art',0);
        """)
    db = store.Store(tmp_path)
    db.put("art", "shared")
    assert db.delete_history([9]) == 1
    assert db.recall(1)[0][4] == "art" and db.get("art") == "shared"
    assert db.record("new", 1, "image", "art") == 10


def test_history_visible_marks_after_resize_and_restart(studio, tmp_path):
    from asciigen.agent.planner import fallback
    from asciigen.engine.animation import Control
    from asciigen.engine.precision import dimensions

    async def run():
        image = demo()
        legacy = studio.run("banana", image=image, retained=fallback("banana"))
        entries = []
        for mode in ("rgb", "gray"):
            entry = studio.precision(
                image, dimensions(image, studio.s, mode, 120), Control(), lambda _: None
            )
            studio.remember(entry)
            entries.append(entry.history_id)
        app = StudioApp(studio)
        async with app.run_test(size=(80, 24)) as pilot:
            app.trail = [legacy.history_id, *entries]
            app.reopen(legacy)
            await pilot.press("f3", "space", "down", "down", "space")
            assert app.history_marks == {legacy.history_id, entries[-1]}
            await pilot.resize_terminal(100, 30)
            await pilot.pause(0.3)
            rendered = "\n".join(screen(app))
            assert rendered.count("[*]") == 2 and "2 marked" in rendered
            assert "[ ]" in rendered
            await pilot.press("ctrl+d")
            summary = "\n".join(screen(app))
            assert f"#{legacy.history_id}, #{entries[-1]}" in summary
            await pilot.press("n", "ctrl+d", "escape")
            assert len(studio.store.history()) == 3
            assert "\n".join(screen(app)).count("[*]") == 2
            await pilot.press("ctrl+d", "y")
            assert [row[0] for row in studio.store.history()] == entries[:1]
            assert app.trail == entries[:1]
            await pilot.press("escape")
            await app.interact("/back")
            assert app.result.history_id == entries[0]
            await pilot.press("f3", "ctrl+a")
            assert "\n".join(screen(app)).count("[*]") == 1
            await pilot.press("space")
            assert "[*]" not in "\n".join(screen(app))
        reopened = Studio(studio.s, store.Store(tmp_path))
        assert reopened.restore(entries[0]).master.spec.mode == "rgb"
        for idx in [entries[1], legacy.history_id]:
            with pytest.raises(ValueError, match="Unknown history ID"):
                reopened.restore(idx)

    asyncio.run(run())
