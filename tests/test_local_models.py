import os

import pytest

from asciigen.agent.studio import Studio
from asciigen.config import Settings
from asciigen.engine.store import Store


@pytest.mark.skipif(
    os.getenv("ASCIIGEN_GPU_TEST") != "1", reason="requires cached SDXL, CUDA and local Ollama"
)
def test_local_models(tmp_path, monkeypatch):
    import ipaddress
    import socket

    original = socket.socket.connect

    def local_connect(sock, address):
        if isinstance(address, tuple):
            assert ipaddress.ip_address(address[0]).is_loopback, f"External connection {address}"
        return original(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_connect)
    r = Studio(Settings(seed=71), Store(tmp_path)).run("banana")
    assert r.plan.recognized and r.image.size == (512, 512) and not r.report["blank"]


@pytest.mark.skipif(os.getenv("ASCIIGEN_GPU_TEST") != "1", reason="requires cached SDXL and CUDA")
def test_cancel_real_diffusion():
    import torch

    from asciigen.engine.animation import Cancelled, Control
    from asciigen.engine.imagegen import generate, snapshot

    s = Settings(steps=4)
    ctrl = Control()
    before = torch.cuda.memory_allocated()

    def cancel_on_step(message):
        if message == "Diffusion · 1/4":
            ctrl.stop.set()

    with pytest.raises(Cancelled):
        generate(snapshot(s), s, "a single mountain", 42, ctrl, cancel_on_step)
    assert torch.cuda.memory_allocated() <= before + 8 * 2**20
