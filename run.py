#!/usr/bin/env python3
"""Pan Jan entry point.

Runs the web UI and the voice loop together (default), or either alone.

    python run.py             # voice loop + web UI
    python run.py --web-only  # just the web UI
    python run.py --voice-only# just the voice loop
    python run.py --text      # type instead of talk (no audio hardware)
    python run.py --voice-demo "która godzina"   # full audio pipeline, no mic/speaker
    python run.py --transcribe question.wav       # STT a WAV file
"""

from __future__ import annotations

import argparse
import logging
import threading

from panjan import config
from panjan.assistant import Assistant


def start_web(assistant: Assistant) -> None:
    import uvicorn

    from panjan.web.app import create_app

    cfg = assistant.cfg.web
    app = create_app(assistant)
    logging.getLogger("panjan").info("Web UI on http://%s:%s", cfg.host, cfg.port)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="warning")


def run_voice_demo(assistant: Assistant, text: str) -> None:
    """Run the entire voice pipeline without a mic or speaker.

    text → Piper (WAV) → Vosk (STT) → brain → Piper (reply WAV). This is how you
    exercise the real audio engines inside Docker, where live audio isn't available.
    """
    import tempfile
    from pathlib import Path

    tmp = Path(tempfile.gettempdir())
    question_wav = tmp / "panjan_question.wav"
    reply_wav = Path("reply.wav")

    print(f"🗣️  Symuluję pytanie: {text!r}")
    assistant.tts.synthesize_to_file(text, str(question_wav))
    print(f"   → zapisano nagranie: {question_wav}")

    heard = assistant.stt.transcribe_file(question_wav)
    print(f"👂 STT rozpoznał: {heard!r}")

    reply = assistant.handle_text(heard or text)
    print(f"🤖 Odpowiedź: {reply!r}")

    assistant.tts.synthesize_to_file(reply, str(reply_wav))
    print(f"🔊 → zapisano odpowiedź: {reply_wav.resolve()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Pan Jan voice assistant")
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--web-only", action="store_true", help="run only the web UI")
    parser.add_argument("--voice-only", action="store_true", help="run only the voice loop")
    parser.add_argument("--text", action="store_true", help="text mode (no audio)")
    parser.add_argument("--voice-demo", metavar="TEXT", default=None,
                        help="simulate the full voice pipeline offline (no mic/speaker)")
    parser.add_argument("--transcribe", metavar="WAV", default=None,
                        help="transcribe a WAV file and print the text")
    parser.add_argument("--mic-test", action="store_true",
                        help="record from the mic and print what STT heard (loop)")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    cfg = config.load(args.config)
    assistant = Assistant(cfg)

    if args.transcribe:
        print(assistant.stt.transcribe_file(args.transcribe))
        return

    if args.mic_test:
        print("Mic test — speak after the prompt; Ctrl-C to quit.\n")
        assistant.stt._ensure_model()
        while True:
            try:
                input("Press Enter, then speak… ")
                heard = assistant.stt.listen()
                print(f"  heard: {heard!r}\n")
            except (EOFError, KeyboardInterrupt):
                print()
                break
        return

    if args.voice_demo is not None:
        run_voice_demo(assistant, args.voice_demo)
        return

    if args.text:
        assistant.run_text_loop()
        return

    if args.voice_only:
        assistant.run_voice_loop()
        return

    if args.web_only:
        start_web(assistant)
        return

    # Default: web UI in a background thread, voice loop in the foreground.
    if cfg.web.enabled:
        threading.Thread(target=start_web, args=(assistant,), daemon=True).start()
    assistant.run_voice_loop()


if __name__ == "__main__":
    main()
