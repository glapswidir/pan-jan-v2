# Pan Jan 🎙️

A local-first, offline voice assistant ("Alexa for Raspberry Pi"). Talk to it,
it talks back — no cloud, no per-request fees. Comes with a web interface for
managing and creating new skills.

**Speaks and understands Polish** out of the box (Polish STT model, Polish neural
voice, Polish persona). Swap the models/voice/persona in `config.yaml` for any
other language.

```
  🎤  →  wake word  →  speech-to-text  →  skill router  →  text-to-speech  →  🔊
                                            │
                                            ├─ matched skill  (deterministic)
                                            └─ local LLM      (fallback chat)
```

## Stack (all local / free)

| Stage          | Default engine                          | Why                                  |
| -------------- | --------------------------------------- | ------------------------------------ |
| Wake word      | [openWakeWord](https://github.com/dscripka/openWakeWord) | No license key, runs on a Pi (English phrase) |
| Speech-to-text | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (accurate) / [Vosk](https://alphacephei.com/vosk/) (light) | Whisper for commands, Vosk for the wake word |
| LLM            | [Ollama](https://ollama.com/)           | Local Polish-capable model (`qwen2.5:3b`) |
| Text-to-speech | [Piper](https://github.com/rhasspy/piper) | Polish neural voice (`pl_PL-darkman`, male) |
| Web UI         | FastAPI + vanilla JS                     | Lightweight skill management         |

Every engine sits behind a small interface (`panjan/audio/*.py`, `panjan/llm/`)
so you can swap in faster-whisper, Porcupine, etc. without touching the rest.

## Quick start

One script sets up everything (Python deps, Polish speech models, and the local
LLM). Works on macOS and Debian/Raspberry Pi OS:

```bash
./bootstrap.sh           # everything
./bootstrap.sh --no-llm  # skip the LLM (Ollama) for now
./bootstrap.sh --no-audio --no-llm   # web/skill development only

# then:
source .venv/bin/activate
python run.py            # full voice mode (mic/speaker, e.g. the Pi)
```

Open the web interface at **http://<host>:8080**.

Prefer Make? `make setup` runs the same thing — see `make help` for shortcuts.

<details>
<summary>What bootstrap.sh does (manual steps)</summary>

```bash
sudo apt install -y python3-venv portaudio19-dev libsndfile1   # Debian/Pi
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-audio.txt
python -m panjan.setup_models           # Polish Vosk + Piper models
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b                   # the model named in config.yaml
```
</details>

## Run modes

```bash
python run.py             # voice assistant + web UI  (default)
python run.py --web-only  # just the web UI (develop skills on your laptop)
python run.py --text      # type instead of talk (no audio hardware needed)
python run.py --voice-demo "która godzina"   # offline full audio pipeline, no mic
```

`--text` mode is the easiest way to develop on a Mac/PC before deploying to the Pi.

## Run in Docker (simulate the Raspberry Pi)

Reproduces the Pi's Debian software environment — useful to try the install and
run the app without touching your machine. **Live mic/speaker aren't available in
Docker on macOS**, so use `--voice-demo` / `--transcribe` (file-based) to exercise
the audio engines, and a real Pi for the live wake-word loop.

```bash
docker compose build
docker compose run --rm panjan python -m panjan.setup_models   # Polish models
docker compose up -d ollama
docker compose exec ollama ollama pull qwen2.5:3b
docker compose up panjan                                       # UI -> :8080

# Full voice pipeline end-to-end, no mic/speaker:
docker compose run --rm panjan python run.py --voice-demo "która godzina"
```

(`make docker-build`, `make docker-up`, `make docker-demo` wrap these.)

## Language (Polish by default)

Pan Jan ships configured for Polish. The pieces that make that work:

| Piece | Where | Polish setting |
| ----- | ----- | -------------- |
| Speech-to-text | `config.yaml` → `stt.model_path` | `vosk-model-small-pl-0.22` |
| Voice | `config.yaml` → `tts.voice` | `pl_PL-darkman-medium.onnx` (male) |
| LLM replies | `config.yaml` → `assistant.persona` | system prompt forces Polish |
| Built-in skills | `panjan/skills/builtin/` | Polish triggers + replies |

To switch language, change those three config values (pick a [Vosk model](https://alphacephei.com/vosk/models)
and a [Piper voice](https://github.com/rhasspy/piper/blob/master/VOICES.md) for the
target language, edit the persona), update `panjan/setup_models.py`'s download
URLs, and translate the built-in skills' trigger phrases.

**Wake word:** Pan Jan wakes on the Polish word **"Janie"** by default, using the
`vosk` wake-word engine (`config.yaml` → `wakeword.engine: vosk`) — it reuses the
Polish speech model to spot any phrase with no training. Change `wakeword.phrase`
to use a different word. The lower-CPU `openwakeword` engine is also available,
but its bundled models are English ("hey_jarvis", "alexa", ...); custom phrases
there require training a `.onnx` model.

## Conversation (follow-up) mode

After the wake word, Pan Jan stays awake and keeps taking commands until you say
a **sleep word** or fall silent — no need to repeat "Janie" each turn. Configure
it under `conversation:` in `config.yaml`:

```yaml
conversation:
  follow_up: true            # set false for one-shot (wake → single command)
  idle_timeout: 8            # seconds of silence before going back to sleep
  ack: "Słucham, waszmość?"  # spoken right after the wake word
  goodbye: "Bywaj zdrów, waszmość!"
  sleep_words: ["śpij", "bywaj", "dziękuję", "do widzenia", "koniec"]
```

## Improving recognition accuracy

Speech recognition quality is mostly about the STT model. In order of impact:

1. **Use the Whisper engine** (the default) — far more accurate for Polish than
   Vosk. `stt.engine: whisper` in `config.yaml`.
2. **Pick a bigger Whisper model** — `stt.whisper_model`: `tiny` → `base` →
   `small` → `medium` → `large-v3`. Bigger = more accurate, slower. `small` is a
   good laptop/Pi-5 balance; `medium`/`large-v3` on a fast PC are excellent;
   `base`/`tiny` for a slow Pi.
3. **A good mic helps a lot** — a USB mic or ReSpeaker HAT beats a laptop mic in
   a noisy room; the recognizer can't recover words it never captured cleanly.
4. **Tune capture** — `stt.silence_timeout` (how soon an utterance ends) and the
   VAD; speak a touch slower.

The wake word still uses the small Vosk model (cheap to run continuously). If
"Janie" triggers unreliably, download the larger Vosk model
(`models/vosk-model-pl-0.22`) and point `stt.vosk_model_path` at it.

## Writing a skill

Skills are plain Python files in `panjan/skills/builtin/` (or any dir listed in
`config.yaml`). The web UI can scaffold one for you, or write it by hand:

```python
from panjan.skills.base import Skill, SkillResult

class HelloSkill(Skill):
    name = "powitanie"
    description = "Wita użytkownika."
    examples = ["przywitaj się", "cześć", "dzień dobry"]

    def can_handle(self, text: str) -> float:
        return 1.0 if "cześć" in text.lower() or "dzień dobry" in text.lower() else 0.0

    def handle(self, text: str, ctx) -> SkillResult:
        return SkillResult.speak("Dzień dobry! Pan Jan do usług.")
```

Drop the file in the skills dir — it hot-reloads, no restart needed. See
`panjan/skills/base.py` for the full API and `panjan/skills/builtin/` for examples.

## Configuration

All knobs live in `config.yaml` — wake word, model names, voice, ports, skill
directories. See comments there.

## Project layout

```
run.py                     entry point (voice loop + web server)
config.yaml                all configuration
panjan/
  config.py                config loader
  assistant.py             orchestrates the voice pipeline
  audio/
    wakeword.py            wake-word detection (openWakeWord)
    stt.py                 speech-to-text (Vosk)
    tts.py                 text-to-speech (Piper)
  llm/
    client.py              Ollama client
  skills/
    base.py                Skill base class + SkillResult
    registry.py            discovery, hot-reload, routing
    builtin/               shipped skills
  web/
    app.py                 FastAPI app (REST + UI)
    templates/index.html   skill manager UI
```
