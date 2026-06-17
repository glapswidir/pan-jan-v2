"""Download the offline models Pan Jan needs (Vosk STT + Piper voice).

Run once after install:

    python -m panjan.setup_models

Uses only the stdlib so it works before audio deps are installed.
"""

from __future__ import annotations

import sys
import urllib.request
import zipfile
from pathlib import Path

from panjan import config

MODELS_DIR = config.ROOT / "models"

VOSK_URL = "https://alphacephei.com/vosk/models/vosk-model-small-pl-0.22.zip"

# Piper voice (Polish, male): small .onnx model + its .json config.
PIPER_BASE = ("https://huggingface.co/rhasspy/piper-voices/resolve/main/"
              "pl/pl_PL/darkman/medium/")
PIPER_FILES = ["pl_PL-darkman-medium.onnx", "pl_PL-darkman-medium.onnx.json"]


def _download(url: str, dest: Path) -> None:
    if dest.exists():
        print(f"  ✓ {dest.name} (already present)")
        return
    print(f"  ↓ {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)  # noqa: S310 - trusted URLs
    tmp.rename(dest)
    print(f"  ✓ {dest.name}")


def setup_vosk() -> None:
    print("Vosk (speech-to-text):")
    target = MODELS_DIR / "vosk-model-small-pl-0.22"
    if target.exists():
        print("  ✓ model already extracted")
        return
    zip_path = MODELS_DIR / "vosk.zip"
    _download(VOSK_URL, zip_path)
    print("  … extracting")
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(MODELS_DIR)
    zip_path.unlink()
    print("  ✓ extracted")


def setup_piper() -> None:
    print("Piper (text-to-speech):")
    for name in PIPER_FILES:
        _download(PIPER_BASE + name, MODELS_DIR / name)


def main() -> int:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        setup_vosk()
        setup_piper()
    except Exception as exc:  # pragma: no cover
        print(f"\nDownload failed: {exc}", file=sys.stderr)
        return 1
    print("\nAll models ready. Wake-word models are fetched automatically by "
          "openWakeWord on first run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
