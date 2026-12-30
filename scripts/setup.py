"""Bootstrap the repository's virtual environment. Run from either setup wrapper."""

import argparse
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
if sys.version_info < (3, 11) or sys.prefix == sys.base_prefix:
    sys.exit("Run in a Python 3.11+ virtual environment.")
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--dev", action="store_true")
parser.add_argument("--ai", action="store_true", help="install CUDA dependencies and offer Turbo")
parser.add_argument("--quality", action="store_true", help="also offer SDXL Base")
args = parser.parse_args()
pip = [sys.executable, "-m", "pip", "install"]
extras = []
if args.dev:
    extras.append("dev")
if args.ai or args.quality:
    extras.append("ai")
    print(
        "Installing CUDA dependencies (several GB). Model downloads require separate confirmation.",
        flush=True,
    )
    subprocess.run(
        [*pip, "torch==2.9.1", "--index-url", "https://download.pytorch.org/whl/cu128"], check=True
    )
target = ".[" + ",".join(extras) + "]" if extras else "."
subprocess.run([*pip, "-e", target], cwd=root, check=True)
if args.ai or args.quality:
    subprocess.run(
        [
            sys.executable,
            str(root / "scripts" / "provision.py"),
            *(["--quality"] if args.quality else []),
        ],
        check=True,
    )
else:
    print("Demo ready. Use --ai (PowerShell -AI) for model setup.")
print("Launch from the repository root:")
print(
    r".\.venv\Scripts\asciigen.exe --offline"
    if sys.platform == "win32"
    else ".venv/bin/asciigen --offline"
)
