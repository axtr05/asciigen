import asyncio

from textual.widgets import Input

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine.render import demo
from asciigen.engine.store import Store
from asciigen.ui.app import StudioApp


def test_interactive(tmp_path):
    async def check():
        app = StudioApp(Studio(Settings(speed=0), Store(tmp_path)))
        async with app.run_test(size=(85, 40)) as pilot:
            await pilot.press("/", "t", "e", "x", "t", "space", "h", "i", "enter")
            await pilot.pause(0.3)
            assert app.result and app.result.image is None
            await app.command("speed", "2")
            app.start("moon", demo())
            await pilot.pause(0.2)
            await pilot.resize_terminal(45, 25)
            await pilot.press("ctrl+k")
            await pilot.pause(0.5)
            assert app.result.prompt == "moon"
            await pilot.resize_terminal(35, 20)
            await pilot.pause(0.6)
            assert max(map(len, app.result.art.splitlines())) <= 35
            app.start("sphere", demo())
            await pilot.press("escape")
            await pilot.pause(0.3)
            assert not app.busy
            app.action_recall()
            assert app.query_one(Input).value
            await app.command("full", "")
            assert app.screen.has_class("expanded")

    asyncio.run(check())
