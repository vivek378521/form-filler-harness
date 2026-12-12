"""Set up an isolated environment on first launch, then serve the local app."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".venv"
PYTHON = ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def main():
    parser = argparse.ArgumentParser(description="Form Filler Harness")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--setup-only", action="store_true", help="Install dependencies and exit")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Use Python 3.11 or newer.")
    os.chdir(ROOT)
    if not PYTHON.exists():
        venv.create(ENV, with_pip=True)
    stamp = ENV / ".form-filler-requirements"
    requirements = Path("requirements.txt").read_text()
    if args.setup_only or not stamp.exists() or stamp.read_text() != requirements:
        print("Setting up Form Filler Harness…", flush=True)
        subprocess.run([PYTHON, "-m", "pip", "install", "-r", "requirements.txt"], check=True)
        subprocess.run([PYTHON, "-m", "playwright", "install", "chromium"], check=True)
        stamp.write_text(requirements)
    if args.setup_only:
        return
    print(f"Open http://127.0.0.1:{args.port} in your browser. Press Ctrl+C to stop.", flush=True)
    os.execv(
        PYTHON,
        [
            str(PYTHON),
            "-m",
            "uvicorn",
            "form_filler.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(args.port),
        ],
    )


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
