import asyncio
import errno
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from asciigen.config import Settings
from asciigen.engine import imagegen, render
from asciigen.ui import local


def test_windows_geometry_and_lock(monkeypatch, tmp_path):
    windows = SimpleNamespace(platform="win32")
    monkeypatch.setattr(render, "sys", windows)
    assert render.terminal_geometry() == bytes(8)
    assert render.ratio(Settings(cell_ratio=0.45)) == 0.45
    render.font_file.cache_clear()
    try:
        assert render.font_file() == "consola.ttf"
    finally:
        render.font_file.cache_clear()
    monkeypatch.setattr(imagegen, "sys", windows)
    locking = Mock()
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(locking=locking, LK_NBLCK=2))
    with (tmp_path / "lock").open("a") as file:
        imagegen.lock_device(file)
        locking.assert_called_once_with(file.fileno(), 2, 1)
        locking.side_effect = OSError(errno.EACCES, "busy")
        with pytest.raises(BlockingIOError):
            imagegen.lock_device(file)


def test_windows_clipboard(monkeypatch):
    monkeypatch.setattr(local, "WINDOWS", True)
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    send = Mock()
    monkeypatch.setattr(local.subprocess, "run", send)
    art = "  $() | @  \n ⠛"
    assert "accepted" in asyncio.run(local.copy_grid(art, Mock()))
    assert send.call_args.kwargs["input"] == art.encode()
    assert art not in str(send.call_args.args)
    send.side_effect = OSError()
    assert "failed" in asyncio.run(local.copy_grid(art, Mock()))
