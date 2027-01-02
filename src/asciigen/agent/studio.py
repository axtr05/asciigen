import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from enum import StrEnum, auto
from pathlib import Path

from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from asciigen.agent.intent import Intent, resolve_intent
from asciigen.agent.planner import Plan, illustration_prompt, plan
from asciigen.config import ROOT, Settings
from asciigen.engine.animation import Cancelled, Control, typography
from asciigen.engine.evaluate import ANSI, evaluate, select_render
from asciigen.engine.imagegen import PipelineSlot, device_lease, generate, snapshot
from asciigen.engine.precision import (
    Grid,
    PrecisionOptions,
    Spec,
    convert,
    fitted,
    grid_font,
    nearest,
)
from asciigen.engine.render import compact_grid, dimensions, font_file, snapshot_geometry
from asciigen.engine.store import Store, key


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Subject(Args):
    text: str = Field(min_length=1, max_length=800)


class ImageRequest(Args):
    prompt: str = Field(min_length=1, max_length=4000)
    seed: int = Field(ge=0, le=2**32 - 1)


class Registry:
    def __init__(self):
        self.tools = {}

    def add(self, name, schema, fn):
        self.tools[name] = (schema, fn)

    def call(self, name, **kwargs):
        schema, fn = self.tools[name]
        return fn(**schema.model_validate(kwargs).model_dump())


class State(StrEnum):
    IDLE = auto()
    UNDERSTANDING = auto()
    PLANNING = auto()
    CACHE_LOOKUP = auto()
    LOADING_MODEL = auto()
    GENERATING_IMAGE = auto()
    RENDERING = auto()
    VALIDATING = auto()
    COMPLETE = auto()
    CANCELLED = auto()
    ERROR = auto()


@dataclass
class Result:
    prompt: str
    seed: int
    art: str
    image: Image.Image | None
    report: dict = field(default_factory=dict)
    plan: Plan | None = None
    cache_hit: bool = False
    image_key: str = ""
    art_key: str = ""
    settings: Settings | None = None
    history_id: int | None = None
    font: str = "slant"
    master: Grid | None = None
    preview: Grid | None = None


def local_path(value):
    import os
    import shlex
    from urllib.parse import unquote, urlsplit

    text = str(value).strip()
    if not text or not text.isprintable():
        raise ValueError("Enter a local image path")
    if text.startswith("file://"):
        url = urlsplit(text)
        if url.netloc not in ("", "localhost"):
            raise ValueError("Use a local file")
        text = unquote(url.path)
        if os.name == "nt":
            text = text.lstrip("/")
    elif len(text) > 1 and text[0] in ("'", '"') and text[-1] == text[0]:
        text = text[1:-1]
    elif os.name != "nt" and "\\ " in text:
        parts = shlex.split(text)
        if len(parts) == 1:
            text = parts[0]
    if not text.isprintable() or text.startswith(("//", r"\\")):
        raise ValueError("Use a local image file")
    return Path(text).expanduser()


def read_image(path):
    path = Path(path).expanduser()
    if not path.is_file():
        raise FileNotFoundError("Image file not found")
    if path.stat().st_size > 128 * 2**20:
        raise ValueError("Image file exceeds 128 MiB")
    try:
        with Image.open(path, formats=("PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF")) as im:
            if im.width * im.height > 32_000_000:
                raise ValueError("Image exceeds 32 megapixels")
            if getattr(im, "is_animated", False) or getattr(im, "n_frames", 1) != 1:
                raise ValueError("Choose a static, single-frame image")
            oriented = ImageOps.exif_transpose(im)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                rgba = oriented.convert("RGBA")
                rgb = Image.new("RGB", oriented.size)
                rgb.paste(rgba, mask=rgba.getchannel("A"))
                return rgb
            return oriented.convert("RGB")
    except (Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError(
            "Corrupt or unsupported image. Try PNG, JPEG, WebP, BMP, TIFF or static GIF."
        ) from exc


def asset(text):
    directory = ROOT / "assets"
    return next(
        (
            p
            for p in directory.glob("*")
            if not p.is_symlink()
            and p.is_file()
            and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
            and p.stem.casefold() == text.casefold()
        ),
        None,
    )


class SavedContext(BaseModel):
    precision: Spec | None = None
    plan: Plan | None = None
    settings: Settings
    font: str = "slant"


class Studio:
    def __init__(self, settings=None, store=None, slot=None):
        self.s = settings or Settings.load()
        self.store = store or Store(limit=self.s.cache_mb)
        self.slot = slot or PipelineSlot()
        self.state = State.IDLE

    def precision(
        self,
        image,
        spec,
        control,
        log,
        bounds=None,
        *,
        prompt=None,
        seed=0,
        plan=None,
        image_key="",
        search=nearest,
    ):
        control.check()
        ik = image_key or key("import", image.size, hashlib.sha256(image.tobytes()).hexdigest())
        ak = key(
            "precision-v4" if spec.ink_revision == 2 else "precision-v3",
            ik,
            spec.model_dump(
                exclude=(
                    {"ink_revision", "background"}
                    if spec.ink_revision == 1
                    else {"background"}
                    if spec.background == "black"
                    else set()
                )
            ),
            grid_font(self.s, spec.style),
            self.s.font_px,
        )
        grid = Grid.unpack(spec, self.store.get(ak))
        hit = grid is not None
        if not hit:
            with control.measure("precision_master"):
                grid = convert(image, self.s, spec, control.check, log, search)
        preview = fitted(image, self.s, grid, bounds, control.check)
        control.check()
        log("Caching local artwork")
        if self.store.get(ik) is None:
            self.store.put(ik, image)
        if not hit:
            self.store.put(ak, grid.data.tobytes())
        control.check()
        label = "ASCII Neutral" if spec.background == "neutral" else spec.style.title()
        return Result(
            prompt or f"Image · {spec.mode.upper()} · {label} · {spec.width}×{spec.height}",
            seed,
            grid.text(),
            image,
            report={
                **spec.model_dump(),
                "source_pixels": image.size,
                "image_calls": control.image_calls,
            },
            plan=plan,
            cache_hit=hit,
            image_key=ik,
            art_key=ak,
            settings=self.s.model_copy(),
            master=grid,
            preview=preview,
        )

    def remember(self, result):
        meta = SavedContext(
            precision=result.master.spec if result.master else None,
            plan=result.plan,
            settings=result.settings,
            font=result.font,
        )
        result.history_id = self.store.record(
            result.prompt, result.seed, result.image_key, result.art_key, meta.model_dump()
        )

    def cached_art(self, art_key, settings):
        art = self.store.get(art_key)
        if not isinstance(art, str) or not art:
            return None
        plain = ANSI.sub("", art) if settings.mode in {"color", "gray"} else art
        if not plain.replace("\n", "").isprintable():
            return None
        if settings.mode == "ascii" and not plain.isascii():
            return None
        return art

    def restore(self, history_id):
        row, meta = self.store.recall(history_id)
        context = SavedContext.model_validate(meta or {"settings": self.s})
        idx, prompt, seed, ik, ak = row
        im = self.store.get(ik) if ik else None
        master = None
        if context.precision:
            master = Grid.unpack(context.precision, self.store.get(ak))
            art = master.text() if master else None
        else:
            art = self.cached_art(ak, context.settings)
        if art is None or (ik and master is None and not isinstance(im, Image.Image)):
            raise ValueError("Artwork evicted from the local cache")
        if not isinstance(im, Image.Image):
            im = None
        return Result(
            prompt,
            seed,
            art,
            im,
            plan=context.plan,
            cache_hit=True,
            image_key=ik,
            art_key=ak,
            settings=context.settings,
            history_id=idx,
            font=context.font,
            master=master,
        )

    def run(
        self,
        prompt,
        *,
        image=None,
        text=False,
        bounds=None,
        control=None,
        log=lambda _: None,
        font="bold",
        record=True,
        fresh=False,
        retained: Plan | None = None,
        edit=False,
        source_key="",
        precision: PrecisionOptions | Spec | None = None,
        search=nearest,
    ):
        start = time.perf_counter()
        s = self.s.inference_settings()
        control = control or Control()
        seed = s.seed if s.seed is not None else secrets.randbits(32)
        reg = Registry()

        def enter(state):
            control.check()
            self.state = state
            log(state.value.replace("_", " ").capitalize())

        try:
            with control.measure("input_validation"):
                prompt = Subject(text=prompt.strip()).text
                if not prompt.isprintable():
                    raise ValueError("Enter a printable single-line prompt")
            with control.measure("prompt_normalization"):
                subject = " ".join(prompt.split())
            reg.add("resolve_intent", Subject, resolve_intent)
            if image is None and not text and retained is None:
                decision = reg.call("resolve_intent", text=subject)
                if decision.intent == Intent.TEXT:
                    text = True
                    prompt = decision.argument
                    log("Lettering request or standalone nonvisual concept · typography")
                elif decision.intent != Intent.VISUAL:
                    raise ValueError(
                        decision.argument
                        if decision.intent in (Intent.CLARIFY, Intent.INVALID)
                        else "Use the interactive studio for this operation"
                    )
                s.deep = s.deep or decision.path == "deep"
            if edit:
                if retained is None:
                    raise ValueError("A prior visual plan is required")
                s.deep = True

            def direct_art(text):
                if retained is None:
                    return plan(text, s, control, log, store=self.store)
                if not edit:
                    return retained
                request = json.dumps(
                    dict(
                        subject=retained.subject,
                        composition=retained.composition[:240],
                        prior_direction=retained.image_prompt[:600],
                        recent_edits=[
                            instruction[:180] for instruction in retained.modifications[-2:]
                        ],
                        style=retained.style[:160],
                        latest_edit=text,
                    ),
                    ensure_ascii=False,
                )
                updated = plan(request, s, control, log, store=self.store)
                if updated.tool != "generate_image" or control.used_fallback:
                    log("Using prior visual direction with requested edit")
                    updated = retained.model_copy(
                        update={"image_prompt": (text + ", " + retained.image_prompt)[:1600]}
                    )
                return updated.model_copy(
                    update={"modifications": [*retained.modifications[-3:], text]}
                )

            reg.add(
                "construct_artistic_plan",
                Subject,
                direct_art,
            )
            reg.add("search_local_assets", Subject, asset)
            reg.add(
                "render_typography",
                Subject,
                lambda text: typography(
                    text, (bounds or s.canvas)[0], font, (bounds or s.canvas)[1], s.font
                ),
            )
            p = retained
            im = image
            ik = source_key
            art = None
            enter(State.UNDERSTANDING)
            if im is None and not text and retained is None:
                local = reg.call("search_local_assets", text=prompt)
                if local:
                    im = read_image(local)
                    log("Matched local asset")
            if im is None and not text:
                enter(State.PLANNING)
                with device_lease(control):
                    self.slot.trim(s)
                    with control.measure("planning"):
                        p = reg.call("construct_artistic_plan", text=subject)
                    text = p.tool == "render_typography"
                    if not text:
                        enter(State.CACHE_LOOKUP)
                        path = snapshot(s)
                        p = p.model_copy(
                            update={
                                "source_resolution": s.resolution,
                                "generation_mode": s.generation,
                            }
                        )
                        desc = illustration_prompt(p)
                        s.negative_prompt = p.negative_prompt if s.profile == "sdxl" else ""

                        def lookup(seed):
                            # Rendering choices cannot change the identity of a source image.
                            prefix = (
                                subject.casefold(),
                                desc,
                                s.checkpoint,
                                path.name,
                                seed,
                                s.resolution,
                            )
                            image_id = key(
                                "image4",
                                *prefix,
                                s.diffusion_steps,
                                s.profile,
                                s.scheduler,
                                s.offload,
                                *((s.negative_prompt,) if s.negative_prompt else ()),
                            )
                            cached_image = self.store.get(image_id)
                            if cached_image is not None:
                                return image_id, cached_image
                            if not s.negative_prompt and (s.scheduler, s.offload) == (
                                "checkpoint",
                                "auto",
                            ):
                                # Reopen Stage 02 rows produced with equivalent implicit or explicit steps.
                                for old_quality in (True, False):
                                    for old_steps in (s.diffusion_steps, None):
                                        legacy = s.model_copy(
                                            update={"steps": old_steps, "quality": old_quality}
                                        )
                                        if legacy.diffusion_steps == s.diffusion_steps:
                                            old_id = key(
                                                "image3", *prefix, old_steps, s.profile, old_quality
                                            )
                                            cached_image = self.store.get(old_id)
                                            if cached_image is not None:
                                                return old_id, cached_image
                            return image_id, None

                        reg.add("search_cached_artwork", Args, lambda: lookup(seed))
                        with control.measure("image_lookup"):
                            ik, im = reg.call("search_cached_artwork")
                            for _ in range(8):
                                if not fresh or im is None:
                                    break
                                seed = secrets.randbits(32)
                                ik, im = reg.call("search_cached_artwork")
                            if fresh and im is not None:
                                raise RuntimeError("Unable to select an unused variation seed")
                        if im is None:
                            enter(State.LOADING_MODEL)

                            def make(prompt, seed):
                                def progress(message):
                                    if message.startswith("Generating ·"):
                                        enter(State.GENERATING_IMAGE)
                                    log(message)

                                control.image_calls += 1
                                return generate(path, s, prompt, seed, control, progress, self.slot)

                            reg.add("generate_image", ImageRequest, make)
                            im = reg.call(p.tool, prompt=desc, seed=seed)
                            control.check()
                            self.store.put(ik, im)
                        else:
                            log("Image cache hit")
            enter(State.RENDERING)
            if precision is not None and not text:
                im = im.convert("RGB") if im.mode != "RGB" else im
                spec = (
                    precision.grid(im, self.s)
                    if isinstance(precision, PrecisionOptions)
                    else precision
                )
                log(spec.estimate)
                result = self.precision(
                    im,
                    spec,
                    control,
                    log,
                    bounds,
                    prompt=prompt,
                    seed=seed,
                    plan=p,
                    image_key=ik,
                    search=search,
                )
                if record:
                    self.remember(result)
                enter(State.COMPLETE)
                if control.profile:
                    control.timings["art_available"] = time.perf_counter() - start
                return result
            report = {}
            hit = False
            if text:
                if p:
                    log("No suitable visual subject · typography")
                art = reg.call("render_typography", text=prompt)
                ak = key("text2", art)
            else:
                if not ik:
                    im = im.convert("RGB")
                    ik = key(im.size, hashlib.sha256(im.tobytes()).hexdigest())
                    if self.store.get(ik) is None:
                        self.store.put(ik, im)
                s = snapshot_geometry(s)
                grid = dimensions(im, s, bounds)
                ak = key(
                    "render8" if compact_grid(s, bounds, *grid) else "render7",
                    ik,
                    bounds,
                    s.mode,
                    s.gamma,
                    s.local_contrast,
                    s.backend,
                    s.dither,
                    grid,
                    s.palette,
                    s.font or font_file(),
                    s.cell_ratio,
                    s.quality,
                    s.refine_neighbors,
                    s.candidates,
                    s.shape_weight,
                    s.font_px,
                    *((s.contrast_strength,) if s.contrast_strength != 1 else ()),
                )
                with control.measure("art_lookup"):
                    art = self.cached_art(ak, s)
                hit = art is not None
                reg.add(
                    "render_ascii",
                    Args,
                    lambda: select_render(im, s, bounds, control.check, control.measure),
                )
                if not hit:
                    art, report = reg.call("render_ascii")
                enter(State.VALIDATING)
                report_key = key("evaluation1", ak, hashlib.sha256(art.encode()).hexdigest())
                cached = self.store.get(report_key) if hit else None
                if cached:
                    try:
                        report = json.loads(cached)
                    except ValueError:
                        report = {}
                if hit and not isinstance(report, dict):
                    report = {}
                recompute = hit and not report
                if recompute:
                    reg.add("evaluate_artwork", Args, lambda: evaluate(im, art, s, bounds))
                    report = reg.call("evaluate_artwork")
                if not hit or recompute:
                    self.store.put(report_key, json.dumps(report))
            control.check()
            if not hit:
                self.store.put(ak, art)
            result = Result(
                prompt, seed, art, im, report, p, hit, ik, ak, self.s.model_copy(), font=font
            )
            if record:
                self.remember(result)
            enter(State.COMPLETE)
            if control.profile:
                control.timings["art_available"] = time.perf_counter() - start
            return result
        except Cancelled:
            self.state = State.CANCELLED
            raise
        except Exception:
            self.state = State.ERROR
            raise
