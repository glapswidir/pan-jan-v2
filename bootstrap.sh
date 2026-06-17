#!/usr/bin/env bash
#
# Pan Jan bootstrap — sets up the whole app on this machine (macOS or Debian/Pi).
#
#   ./bootstrap.sh              # everything: deps + audio models + local LLM
#   ./bootstrap.sh --no-audio   # skip audio engines/models (web/dev only)
#   ./bootstrap.sh --no-llm     # skip Ollama + model pull
#
# Safe to re-run; each step is idempotent. For a Docker-based setup instead,
# see docker-compose.yml.

set -euo pipefail
cd "$(dirname "$0")"

WITH_AUDIO=1
WITH_LLM=1
for arg in "$@"; do
  case "$arg" in
    --no-audio) WITH_AUDIO=0 ;;
    --no-llm)   WITH_LLM=0 ;;
    -h|--help)  sed -n '3,12p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg"; exit 1 ;;
  esac
done

OS="$(uname -s)"
step() { printf "\n\033[1;36m==> %s\033[0m\n" "$1"; }
warn() { printf "\033[1;33m    %s\033[0m\n" "$1"; }

# --- 1. System libraries -----------------------------------------------------
if [ "$WITH_AUDIO" -eq 1 ]; then
  step "Installing system audio libraries"
  if [ "$OS" = "Darwin" ]; then
    if command -v brew >/dev/null 2>&1; then
      brew install portaudio >/dev/null || warn "portaudio install skipped"
    else
      warn "Homebrew not found — install it (brew.sh) if audio playback fails."
    fi
  elif command -v apt-get >/dev/null 2>&1; then
    sudo apt-get update
    sudo apt-get install -y python3-venv portaudio19-dev libsndfile1
  else
    warn "Unknown package manager — install PortAudio manually if needed."
  fi
fi

# --- 2. Python environment ---------------------------------------------------
step "Creating virtual environment (.venv)"
python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --quiet --upgrade pip

step "Installing core Python dependencies"
pip install -r requirements.txt

if [ "$WITH_AUDIO" -eq 1 ]; then
  step "Installing audio engines"
  # openWakeWord (wake word) needs tflite-runtime, which lacks wheels on some
  # platforms (macOS, Python 3.12). Install everything else, then try it best-effort.
  grep -v '^openwakeword' requirements-audio.txt > /tmp/panjan-audio.txt
  pip install -r /tmp/panjan-audio.txt
  if pip install openwakeword >/dev/null 2>&1; then
    echo "    wake word: installed"
  else
    warn "wake word unavailable on this platform (fine for dev; works on the Pi)."
    warn "  -> run without it using:  python run.py --voice-only  after setting"
    warn "     wakeword.enabled: false in config.yaml, or use --text / --voice-demo."
  fi

  step "Downloading Polish speech models (Vosk STT + Piper voice)"
  python -m panjan.setup_models
fi

# --- 3. Local LLM (Ollama) ---------------------------------------------------
if [ "$WITH_LLM" -eq 1 ]; then
  step "Setting up the local LLM (Ollama)"
  if ! command -v ollama >/dev/null 2>&1; then
    if [ "$OS" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
      # Use the cask (full app) — the `ollama` *formula* has shipped builds
      # missing the bundled llama-server runner, which breaks every chat.
      brew install --cask ollama
      open -a Ollama 2>/dev/null || true
    else
      curl -fsSL https://ollama.com/install.sh | sh
    fi
  fi

  # Start the server if it isn't already answering.
  if ! curl -fsS http://localhost:11434/api/tags >/dev/null 2>&1; then
    echo "    starting 'ollama serve' in the background (log: /tmp/ollama.log)"
    nohup ollama serve >/tmp/ollama.log 2>&1 &
    for _ in $(seq 1 30); do
      curl -fsS http://localhost:11434/api/tags >/dev/null 2>&1 && break
      sleep 1
    done
  fi

  MODEL="$(python -c 'from panjan import config; print(config.load().llm.model)')"
  step "Pulling the LLM model: $MODEL (this can be a couple of GB)"
  ollama pull "$MODEL"
fi

# --- Done --------------------------------------------------------------------
step "Setup complete 🎉"
cat <<'EOF'

  Activate the environment first:
    source .venv/bin/activate

  Then run Pan Jan:
    python run.py --text        # type to chat (no audio hardware)
    python run.py --web-only    # skill manager UI -> http://localhost:8080
    python run.py               # full voice mode (needs mic/speaker, e.g. the Pi)

  Try the offline voice pipeline (no mic/speaker needed):
    python run.py --voice-demo "która godzina"

EOF
