"""The assistant orchestrator.

Owns the skill registry and LLM client, and exposes:

* :meth:`handle_text` — turn a transcript into a reply (used by voice loop,
  text mode, and the web "test" console). This is the pure brain; no audio.
* :meth:`run_voice_loop` — the full wake → listen → reply → speak cycle.

Audio engines are created lazily so the brain works without audio hardware.
"""

from __future__ import annotations

import logging
import os
import threading
import time

from panjan.config import Config
from panjan.llm.client import LLMClient
from panjan.skills.base import SkillContext
from panjan.skills.registry import SkillRegistry

log = logging.getLogger("panjan.assistant")


class Assistant:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.registry = SkillRegistry(
            dirs=list(cfg.skills.dirs),
            route_threshold=cfg.skills.route_threshold,
        )
        self.registry.load_all()

        self.llm: LLMClient | None = None
        if cfg.llm.enabled:
            # PANJAN_OLLAMA_HOST lets Docker point at the `ollama` service.
            host = os.environ.get("PANJAN_OLLAMA_HOST", cfg.llm.host)
            self.llm = LLMClient(
                host=host,
                model=cfg.llm.model,
                temperature=cfg.llm.temperature,
                num_predict=cfg.llm.num_predict,
            )

        # Conversation history for the LLM fallback (kept short).
        self.history: list[dict] = []
        # Lazily-created audio engines.
        self._wake = None
        self._stt = None
        self._tts = None

    # --- the brain ---------------------------------------------------------
    def handle_text(self, text: str) -> str:
        """Route a transcript to a skill or the LLM and return the spoken reply."""
        text = text.strip()
        if not text:
            return ""

        self.registry.reload_if_changed()

        skill, score = self.registry.route(text)
        if skill is not None:
            log.info("Routing to skill %r (score=%.2f)", skill.name, score)
            ctx = SkillContext(text=text, llm=self.llm, config=self.cfg,
                               history=self.history)
            try:
                result = skill.handle(text, ctx)
                return result.reply
            except Exception:
                log.exception("Skill %r raised", skill.name)
                return self.cfg.assistant.fallback_reply

        # No skill matched — fall back to the local LLM for free conversation.
        if self.llm is not None:
            if not self.llm.available():
                log.warning(
                    "LLM enabled but unreachable at %s (model %s). Free conversation "
                    "is disabled — start Ollama and `ollama pull %s`. Falling back.",
                    self.llm.host, self.llm.model, self.llm.model,
                )
            else:
                reply = self.llm.chat(
                    prompt=text,
                    system=self.cfg.assistant.persona,
                    history=self.history[-6:],
                )
                if reply:
                    self.history.append({"role": "user", "content": text})
                    self.history.append({"role": "assistant", "content": reply})
                    return reply
                log.warning("LLM returned an empty reply.")
        else:
            log.info("LLM disabled in config; only skills can answer.")

        return self.cfg.assistant.fallback_reply

    # --- audio engines (lazy) ---------------------------------------------
    @property
    def tts(self):
        if self._tts is None:
            from panjan.audio.tts import TextToSpeech
            self._tts = TextToSpeech(voice=str(self.cfg.tts.voice))
        return self._tts

    @property
    def stt(self):
        if self._stt is None:
            from panjan.audio.stt import create_stt
            self._stt = create_stt(self.cfg)
        return self._stt

    @property
    def wake(self):
        if self._wake is None:
            from panjan.audio.wakeword import create_detector
            self._wake = create_detector(self.cfg, str(self.cfg.stt.vosk_model_path))
        return self._wake

    # --- voice loop --------------------------------------------------------
    def run_voice_loop(self) -> None:
        """Blocking: wake word → listen → reply → speak, forever."""
        # Decide up front whether the wake word can run. If not (e.g. macOS has
        # no tflite-runtime), fall back to continuously listening for a command
        # so the loop still works instead of erroring on every iteration.
        use_wake = bool(self.cfg.wakeword.enabled) and self.wake.ensure_available()
        if self.cfg.wakeword.enabled and not use_wake:
            log.warning(
                "Falling back to continuous listening (no wake word). This is "
                "expected on macOS; on the Raspberry Pi install tflite-runtime "
                "for wake-word support, or set wakeword.enabled: false."
            )

        if use_wake:
            log.info("%s is ready. Say the wake word to begin.", self.cfg.assistant.name)
        else:
            log.info("%s is ready. Listening continuously.", self.cfg.assistant.name)
        # Warm up the STT model in the BACKGROUND (Whisper downloads/loads on
        # first use). Doing this synchronously would block the wake-word loop —
        # which is exactly what made "Janie" appear dead on first run.
        def _warmup():
            try:
                self.stt._ensure_model()
                log.info("STT model ready.")
            except Exception as exc:
                log.warning("STT model warm-up failed: %s", exc)

        threading.Thread(target=_warmup, daemon=True).start()

        greeting = self.cfg.assistant.get("greeting") or f"{self.cfg.assistant.name} gotowy."
        self.tts.speak(greeting)

        conv = self.cfg.get("conversation") or {}
        ack = conv.get("ack")
        while True:
            try:
                if use_wake:
                    self.wake.wait_for_wake()
                    if ack:
                        self.tts.speak(ack)
                self._converse(conv)
            except KeyboardInterrupt:
                log.info("Shutting down voice loop.")
                break
            except Exception as exc:
                # Log concisely (avoid huge chained tracebacks) and back off a
                # moment so a persistent error can't become a tight spin loop.
                log.error("Error in voice loop: %s — retrying shortly.", exc)
                time.sleep(1.0)

    def _converse(self, conv: dict) -> None:
        """One awake session: keep handling commands until a sleep word is heard
        or the user falls silent. With ``follow_up`` off it handles a single turn."""
        follow_up = bool(conv.get("follow_up", False))
        sleep_words = [w.lower() for w in conv.get("sleep_words", [])]
        idle_timeout = conv.get("idle_timeout", 8)
        goodbye = conv.get("goodbye", "Do usłyszenia.")

        while True:
            text = self.stt.listen(start_timeout=idle_timeout)
            if not text:
                log.info("Silence — going back to sleep.")
                return
            if sleep_words and any(w in text.lower() for w in sleep_words):
                log.info("Sleep word heard — going back to sleep.")
                self.tts.speak(goodbye)
                return
            reply = self.handle_text(text)
            self.tts.speak(reply)
            if not follow_up:
                return

    # --- text loop (no audio) ---------------------------------------------
    def run_text_loop(self) -> None:
        """Type instead of talk — handy for development without a mic."""
        print(f"{self.cfg.assistant.name} (text mode). Ctrl-C to quit.\n")
        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not text:
                continue
            print(f"{self.cfg.assistant.name}> {self.handle_text(text)}\n")
