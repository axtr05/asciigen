import errno
import gc
import os
import shutil
import subprocess
import sys
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"


def gpu_status():
    if not shutil.which("nvidia-smi"):
        return None
    p = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.free,memory.total",
            "--format=csv,noheader,nounits",
            "-i",
            "0",
        ],
        text=True,
        capture_output=True,
        timeout=6,
    )
    if p.returncode:
        return None
    name, free, total = p.stdout.strip().split(", ")
    return dict(name=name, free=int(free), total=int(total))


def lock_device(file):
    if sys.platform == "win32":
        import msvcrt

        file.seek(0)
        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            if exc.errno != errno.EACCES:
                raise
            raise BlockingIOError from exc
    else:
        import fcntl

        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def lease(root, control):
    with (root / "inference.lock").open("a") as file:
        while True:
            control.check()
            try:
                lock_device(file)
                break
            except BlockingIOError:
                time.sleep(0.1)
        yield


def device_lease(control):
    from asciigen.config import ROOT

    directory = ROOT / ".runtime"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return lease(directory, control)


def snapshot(s):
    try:
        from huggingface_hub import snapshot_download

        path = Path(snapshot_download(s.checkpoint, revision=s.revision, local_files_only=True))
        if not (path / "model_index.json").is_file():
            raise OSError("Missing model index")
        return path
    except (ImportError, OSError) as e:
        raise RuntimeError(
            f"Image model unavailable locally: {s.checkpoint} ({s.revision}). Use scripts/provision.py during setup, or open a PNG with --image."
        ) from e


class PipelineSlot:
    """One parked CPU pipeline per interactive session, accessed under the inference lease."""

    def __init__(self):
        self.key = None
        self.pipe = None
        self.closed = False
        self.parked_at = 0.0

    def take(self, key):
        pipe = self.pipe if self.key == key else None
        self.clear()
        return pipe

    def clear(self):
        self.pipe = None
        self.key = None

    def trim(self, settings):
        import psutil

        if self.pipe is not None and (
            not settings.reuse_pipeline
            or psutil.virtual_memory().available < settings.ram_floor_mb * 2**20
        ):
            self.clear()

    def close(self):
        self.closed = True
        self.clear()

    def park(self, key, pipe):
        if not self.closed:
            self.key = key
            self.pipe = pipe
            self.parked_at = time.monotonic()


@contextmanager
def profile_pipeline(pipe, torch, control):
    """Synchronize only when profiling; restore bound methods after the call."""
    from contextlib import ExitStack
    from functools import wraps

    if not control.profile:
        yield
        return

    def timed(fn, name):
        @wraps(fn)
        def invoke(*args, **kwargs):
            with control.measure(name, torch.cuda.synchronize):
                return fn(*args, **kwargs)

        return invoke

    with ExitStack() as stack:
        for obj, method, name in [
            (pipe, "encode_prompt", "text_encode"),
            (pipe.unet, "forward", "unet"),
            (pipe.vae, "decode", "vae_decode"),
            (pipe.image_processor, "postprocess", "postprocess"),
            (pipe.scheduler, "step", "scheduler_step"),
        ]:
            # Diffusers inspects scheduler.step for optional generator and eta arguments.
            original = getattr(obj, method)
            if method in vars(obj):
                stack.callback(setattr, obj, method, original)
            else:
                stack.callback(delattr, obj, method)
            setattr(obj, method, timed(original, name))
        yield


def prefetch_weights(path, settings, control):
    """Hint the kernel about FP16 weight pages before layer-wise GPU transfers."""
    import psutil

    if not settings.prefetch or not hasattr(os, "posix_fadvise"):
        return
    # Reading beyond available host memory would evict the first layers again.
    weights = [
        p
        for component in ("text_encoder", "text_encoder_2", "unet", "vae")
        for p in sorted((path / component).glob("*.fp16*.safetensors"))
    ]
    if (
        sum(p.stat().st_size for p in weights) + settings.ram_floor_mb * 2**20
        > psutil.virtual_memory().available
    ):
        return
    for p in weights:
        with p.open("rb") as stream:
            for start in range(0, p.stat().st_size, 2**20):
                if start % (16 * 2**20) == 0:
                    control.check()
                try:
                    os.posix_fadvise(stream.fileno(), start, 2**20, os.POSIX_FADV_WILLNEED)
                except OSError:
                    return


def inference(torch, path, s, prompt, seed, control, log, sequential, slot=None):
    import psutil

    with control.measure("diffusion_imports"):
        from accelerate import cpu_offload
        from accelerate.hooks import remove_hook_from_module
        from diffusers import DPMSolverMultistepScheduler, StableDiffusionXLPipeline

    available, total = torch.cuda.mem_get_info()
    if available / 2**20 < s.reserve_mb + 640:
        raise RuntimeError(
            f"Only {available // 2**20} MiB GPU memory free. Retry after other GPU work finishes."
        )
    turbo = s.profile == "turbo"
    steps = s.diffusion_steps
    if turbo and (steps > 4 or s.scheduler != "checkpoint"):
        raise ValueError("Turbo requires its checkpoint scheduler and 1–4 steps")
    strategy = s.offload
    if sequential or available / 2**20 < s.reserve_mb + 3000:
        strategy = "sequential"
    elif strategy == "auto":
        strategy = "model" if available / 2**20 >= s.reserve_mb + 6200 else "sequential"
    identity = (str(path), strategy, s.scheduler)
    if slot:
        slot.trim(s)
    pipe = slot.take(identity) if slot else None
    reused = pipe is not None
    prior_limit = torch.cuda.get_per_process_memory_fraction()
    budget = (available - s.reserve_mb * 2**20 + torch.cuda.memory_reserved()) / total
    torch.cuda.set_per_process_memory_fraction(min(prior_limit, budget))
    try:
        control.check()
        if not reused or control.planner_used or time.monotonic() - slot.parked_at > 30:
            with control.measure("weight_prefetch"):
                prefetch_weights(path, s, control)
        if not reused:
            log("Initializing local diffusion pipeline")
            with control.measure("pipeline_init"):
                pipe = StableDiffusionXLPipeline.from_pretrained(
                    str(path),
                    variant="fp16",
                    torch_dtype=torch.float16,
                    local_files_only=True,
                    use_safetensors=True,
                    add_watermarker=False,
                )
                if s.scheduler == "dpm":
                    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
                        pipe.scheduler.config, algorithm_type="dpmsolver++", solver_order=2
                    )
                pipe.set_progress_bar_config(disable=True)
                pipe.vae.enable_tiling()
                pipe.vae.enable_slicing()
        else:
            log("Reusing CPU diffusion pipeline")
        control.check()
        with control.measure("offload_setup", torch.cuda.synchronize):
            if strategy == "group":
                if not reused:
                    from diffusers.hooks.group_offloading import apply_group_offloading

                    apply_group_offloading(
                        pipe.unet,
                        onload_device=torch.device("cuda:0"),
                        offload_type="block_level",
                        num_blocks_per_group=1,
                    )
                for mod in (pipe.vae, pipe.text_encoder, pipe.text_encoder_2):
                    cpu_offload(mod, torch.device("cuda:0"))
            elif strategy == "model":
                pipe.enable_model_cpu_offload()
            else:
                pipe.enable_sequential_cpu_offload()

        def step(_pipe, index, timestep, kwargs):
            control.check()
            log(f"Diffusion · {index + 1}/{steps}")
            return kwargs

        log(f"Generating · {steps} diffusion steps")
        control.check()
        with (
            torch.inference_mode(),
            profile_pipeline(pipe, torch, control),
            control.measure("diffusion_call", torch.cuda.synchronize),
        ):
            image = pipe(
                prompt=prompt,
                width=s.resolution,
                height=s.resolution,
                num_inference_steps=steps,
                guidance_scale=0.0 if turbo else 6.0,
                **(
                    {"negative_prompt": s.negative_prompt}
                    if not turbo and s.negative_prompt
                    else {}
                ),
                generator=torch.Generator("cpu").manual_seed(seed),
                callback_on_step_end=step,
            ).images[0]
        control.check()
        if (
            slot
            and not slot.closed
            and s.reuse_pipeline
            and psutil.virtual_memory().available >= s.ram_floor_mb * 2**20
        ):
            with control.measure("park_cpu", torch.cuda.synchronize):
                for module in pipe.components.values():
                    if isinstance(module, torch.nn.Module):
                        remove_hook_from_module(module, recurse=True)
                        if any(
                            t.device.type != "cpu"
                            for t in (*module.parameters(), *module.buffers())
                        ):
                            module.to("cpu")
                pipe.scheduler = type(pipe.scheduler).from_config(pipe.scheduler.config)
                # Discard all GPU-side scheduler history and Accelerate hook references.
                pipe._all_hooks = []
                control.check()
                slot.park(identity, pipe)
        return image
    finally:
        del pipe
        torch.cuda.set_per_process_memory_fraction(prior_limit)


def generate(path, s, prompt, seed, control, log, slot=None):
    try:
        with control.measure("torch_import"):
            import torch
    except ImportError as e:
        raise RuntimeError(
            "Install GPU dependencies with scripts/setup.sh --ai or scripts/setup.ps1 -AI"
        ) from e
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable to PyTorch. Check --doctor or use --image.")
    for retry in (False, True):
        control.check()
        try:
            if slot is not None:
                return inference(torch, path, s, prompt, seed, control, log, retry, slot)
            return inference(torch, path, s, prompt, seed, control, log, retry)
        except torch.OutOfMemoryError as exc:
            traceback.clear_frames(exc.__traceback__)
            if retry:
                raise RuntimeError(
                    "CUDA memory exhausted after sequential offload. Reduce resolution or retry with more free VRAM."
                ) from None
            log("CUDA memory exhausted · retrying with sequential offload")
        except BaseException as exc:
            # A caller retaining the exception must not also retain CUDA activations.
            traceback.clear_frames(exc.__traceback__)
            raise
        finally:
            with control.measure("gpu_release"):
                gc.collect()
                torch.cuda.empty_cache()
    raise AssertionError("unreachable")
