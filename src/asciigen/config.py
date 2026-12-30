import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "pyproject.toml").is_file():
    ROOT = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "asciigen"
ASCII = " .'`^\" ,:;Il!i~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$".replace('" ', '"')
PRESETS = {
    "standard": (100, 50),
    "high": (160, 80),
    "ultra": (240, 120),
    "extreme": (320, 160),
    "gallery": (400, 320),
    "master": (480, 320),
}
Mode = Literal["ascii", "gray", "color", "blocks", "braille"]


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)
    model: str = "qwen3:8b"
    deep_model: str = "qwen3:8b"
    checkpoint: str = "stabilityai/sdxl-turbo"
    profile: Literal["turbo", "sdxl"] = "turbo"
    revision: str = "main"
    resolution: int = Field(512, ge=512, le=1024, multiple_of=64)
    steps: int | None = Field(None, ge=1, le=50)
    negative_prompt: str = Field(default="", max_length=300)
    prefetch: bool = True
    timing: bool = False
    reuse_pipeline: bool = True
    ram_floor_mb: int = Field(2304, ge=512, le=32768)
    offload: Literal["auto", "sequential", "group"] = "auto"
    scheduler: Literal["checkpoint", "dpm"] = "checkpoint"
    generation: Literal["configured", "fast", "balanced", "quality"] = "configured"
    reserve_mb: int = Field(640, ge=128, le=4096)
    cache_mb: int = Field(512, ge=1, le=8192)
    seed: int | None = Field(None, ge=0, le=2**32 - 1)
    canvas_width: int | None = Field(None, ge=1, le=640)
    canvas_height: int | None = Field(None, ge=1, le=320)
    mode: Mode = "ascii"
    preset: Literal["standard", "high", "ultra", "extreme", "gallery", "master"] = "ultra"
    backend: Literal["custom", "chafa"] = "custom"
    palette: str = "".join(chr(i) for i in range(32, 127))
    font_px: int = Field(16, ge=8, le=40)
    shape_weight: float = Field(0.8, ge=0, le=3)
    refine_neighbors: bool = True
    candidates: int = Field(3, ge=1, le=4)
    font: str = ""
    cell_ratio: float | None = Field(None, ge=0.2, le=1.5)
    dither: Literal["none", "ordered", "floyd"] = "ordered"
    contrast_strength: float = Field(default=1, ge=0.5, le=2)
    local_contrast: bool = True
    gamma: float = Field(0.95, ge=0.4, le=2)
    animation: Literal["cinematic", "quick", "instant", "extended"] = "cinematic"
    motion: bool = True
    countdown: bool = True
    speed: float = Field(1, ge=0, le=8)
    quality: bool = True
    deep: bool = False
    fit: bool = True
    terminal_shading: bool = True
    live: bool = False

    @property
    def diffusion_steps(self):
        if self.steps is not None:
            return self.steps
        if self.profile == "turbo":
            return 4 if self.quality else 1
        return 28 if self.quality else 18

    def inference_settings(self):
        if self.generation == "configured":
            return self.model_copy()
        base = self.generation == "quality"
        return self.model_copy(
            update=dict(
                profile="sdxl" if base else "turbo",
                checkpoint="stabilityai/stable-diffusion-xl-base-1.0"
                if base
                else "stabilityai/sdxl-turbo",
                resolution=1024 if base else 512,
                steps=28 if base else (1 if self.generation == "fast" else 4),
                revision="main",
                scheduler="checkpoint",
            )
        )

    @property
    def canvas(self):
        w, h = PRESETS[self.preset]
        return self.canvas_width or w, self.canvas_height or h

    @field_validator("palette")
    @classmethod
    def printable(cls, v):
        if len(set(v)) < 2 or len(v) > 128 or any(not 32 <= ord(c) <= 126 for c in v):
            raise ValueError("Choose 2–128 printable ASCII glyphs")
        return v

    @classmethod
    def load(cls, path=None):
        supplied = path or os.environ.get("ASCIIGEN_CONFIG")
        path = Path(supplied or ROOT / "config.toml")
        if not supplied and not path.exists():
            return cls()
        return cls(**tomllib.loads(path.read_text(encoding="utf-8")))
