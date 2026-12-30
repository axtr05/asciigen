import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PIL import Image
from pydantic import ValidationError

from asciigen.agent import studio
from asciigen.agent.planner import Plan, fallback
from asciigen.cli import main
from asciigen.config import Settings
from asciigen.engine import imagegen
from asciigen.engine.animation import Cancelled, Control, frames, typography
from asciigen.engine.render import demo, enhance, font_file, render, templates
from asciigen.engine.store import Store


def test_config(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('preset="extreme"\nseed=0')
    assert Settings.load(p).seed == 0
    for invalid in [dict(preset="huge"), dict(palette="\n"), dict(resolution=513), dict(seed=-1)]:
        with pytest.raises(ValidationError):
            Settings(**invalid)


@pytest.mark.parametrize(
    ("label", "visual"),
    [
        ("skull", True),
        ("a quokka under the stars", True),
        ("freedom", True),
        ("extraordinary", False),
        ("zvbxq", False),
    ],
)
def test_recognition(label, visual):
    p = fallback(label)
    assert p.recognized == visual
    with pytest.raises(ValidationError):
        Plan.model_validate({**p.model_dump(), "recognized": not visual})


def test_dispatch():
    tools = studio.Registry()
    tools.add("label", studio.Subject, lambda text: text)
    assert tools.call("label", text="a") == "a"
    with pytest.raises(ValidationError):
        tools.call("label", text="x", path="/tmp")
    with pytest.raises(KeyError):
        tools.call("shell")


def test_frames():
    s = Settings(preset="standard")
    im = demo()
    art = render(im, s)
    control = Control()
    seq = frames(im, art, s, control)
    assert next(seq) != art
    control.stop.set()
    with pytest.raises(Cancelled):
        next(seq)
    control = Control()
    control.skip.set()
    assert list(frames(im, art, s, control)) == []


def test_glyphs_and_enhancement():
    d, shapes, _ = templates(" /\\@", font_file())
    assert d[0] == 0 and d[-1] == 1
    assert (shapes[1] != shapes[2]).any()
    assert enhance(demo(), 0.9).getextrema()[0] < 10
    for width in [1, 5, 10, 23]:
        assert max(map(len, typography("giraffe" * 4, width).splitlines())) <= width


def test_cache(tmp_path):
    db = Store(tmp_path, 1)
    db.put("old", "a" * 800_000)
    db.put("new", "b" * 800_000)
    assert db.get("old") is None
    assert db.get("new").startswith("bbb")
    s = studio.Studio(Settings(), db)
    a = s.run("sphere", image=demo())
    b = s.run("sphere", image=demo())
    assert not a.cache_hit and b.cache_hit and a.art == b.art
    assert len(db.history()) == 2


def test_generation(tmp_path, monkeypatch):
    im = demo()
    backend = Mock(return_value=im)
    monkeypatch.setattr(studio, "generate", backend)
    monkeypatch.setattr(studio, "plan", lambda text, *_, **kwargs: fallback(text))
    monkeypatch.setattr(studio, "snapshot", lambda _: tmp_path)
    s = studio.Studio(Settings(seed=0, quality=True), Store(tmp_path))
    first = s.run("anime girl", bounds=(40, 20))
    second = s.run("anime girl", bounds=(100, 50))
    backend.assert_called_once()
    assert first.art != second.art and second.seed == 0 and not second.report["blank"]
    assert s.run("zxmq").image is None
    control = Control()
    control.stop.set()
    with pytest.raises(Cancelled):
        s.run("boy", control=control)
    assert s.state == studio.State.CANCELLED


def test_invalid_image(tmp_path):
    p = tmp_path / "art.png"
    p.write_text("bad")
    assert main(["--image", str(p)]) == 1


def test_offline_cli(tmp_path, monkeypatch, capsys):
    import socket

    monkeypatch.setenv("ASCIIGEN_HOME", str(tmp_path))

    def deny(*args, **kwargs):
        raise AssertionError("Unexpected network access")

    monkeypatch.setattr(socket.socket, "connect", deny)
    assert main(["--offline", "--demo", "--quality", "standard"]) == 0
    assert capsys.readouterr().out.isascii()
    assert main(["--offline", "--text", "ç"]) == 0


def test_lease_cancel(tmp_path):
    ctrl = Control()
    with imagegen.lease(tmp_path, ctrl):
        ctrl.stop.set()
        with pytest.raises(Cancelled), imagegen.lease(tmp_path, ctrl):
            pass


def test_oom_retry(monkeypatch, tmp_path):
    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: True, empty_cache=Mock()),
        OutOfMemoryError=MemoryError,
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    calls = Mock(side_effect=[MemoryError(), Image.new("L", (3, 3))])
    monkeypatch.setattr(imagegen, "inference", calls)
    assert imagegen.generate(tmp_path, Settings(), "moon", 1, Control(), print).size == (3, 3)
    assert [c.args[-1] for c in calls.call_args_list] == [False, True]
    calls.side_effect = MemoryError()
    with pytest.raises(RuntimeError, match="memory exhausted"):
        imagegen.generate(tmp_path, Settings(), "moon", 1, Control(), print)


def test_missing_model(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "huggingface_hub", None)
    with pytest.raises(RuntimeError, match="unavailable locally"):
        imagegen.snapshot(Settings())
