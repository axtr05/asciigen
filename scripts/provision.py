"""Offer missing local models. Network access is confined to explicit setup."""

import argparse
import sys
from pathlib import Path

import httpx

from asciigen.agent.planner import URL, local_model
from asciigen.config import Settings

PATTERNS = [
    "model_index.json",
    "scheduler/*.json",
    "tokenizer/*",
    "tokenizer_2/*",
    "*/config.json",
    "*/*.fp16.safetensors",
]


def complete(path):
    return (
        (path / "model_index.json").is_file()
        and (path / "scheduler/scheduler_config.json").is_file()
        and all(
            (path / tokenizer / file).is_file()
            for tokenizer in ("tokenizer", "tokenizer_2")
            for file in ("vocab.json", "merges.txt", "tokenizer_config.json")
        )
        and all(
            (path / part / "config.json").is_file()
            and any(
                f.is_file() and f.stat().st_size for f in (path / part).glob("*.fp16.safetensors")
            )
            for part in ("unet", "vae", "text_encoder", "text_encoder_2")
        )
    )


def confirm(model, size):
    return input(f"Download {model} (about {size})? [y/N] ").strip().lower() in {"yes", "y"}


def planner_ready(check):
    name = Settings().model
    try:
        with httpx.Client(base_url=URL, trust_env=False, timeout=5) as client:
            try:
                local_model(client, name)
            except LookupError:
                print(f"Missing local planner {name}")
                if check or not confirm(name, "5.2 GB"):
                    return False
                with client.stream(
                    "POST", "/api/pull", json={"model": name, "stream": False}, timeout=3600
                ) as response:
                    response.raise_for_status()
                    response.read()
                local_model(client, name)
            print(name, "available locally")
            return True
    except (httpx.HTTPError, ValueError, LookupError) as exc:
        print(f"Check Ollama at {URL} and start it if needed ({exc}).")
        return False


def diffusion_ready(mode, check):
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        sys.exit("Install the AI dependencies first with setup.sh --ai or setup.ps1 -AI.")

    model = Settings(generation=mode).inference_settings().checkpoint
    try:
        path = Path(snapshot_download(model, local_files_only=True))
        if complete(path):
            print(model, "local files found")
            return True
    except (OSError, ValueError):
        pass
    print(f"Missing or incomplete {model}")
    if check or not confirm(model, "7 GB"):
        return False
    path = Path(snapshot_download(model, allow_patterns=PATTERNS))
    if not complete(path):
        print("Incomplete local checkpoint. Rerun setup to resume.")
        return False
    print(model, "local files verified")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quality", action="store_true", help="include SDXL Base in addition to Turbo"
    )
    parser.add_argument("--check", action="store_true", help="local inventory only")
    args = parser.parse_args()
    print("See THIRD_PARTY_NOTICES.md for model terms. Allow extra disk space for caches.")
    ready = planner_ready(args.check)
    for mode in ["balanced", "quality"] if args.quality else ["balanced"]:
        if not diffusion_ready(mode, args.check):
            ready = False
    if not ready:
        sys.exit("Model setup incomplete. Rerun to resume, or use asciigen --demo --tui.")


if __name__ == "__main__":
    main()
