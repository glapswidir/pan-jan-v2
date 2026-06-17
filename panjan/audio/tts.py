"""Text-to-speech via Piper.

Synthesizes speech to a numpy buffer and plays it through the default output
device. Falls back to the system ``say``/``espeak`` command if Piper is missing,
so the assistant still talks during early setup.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

log = logging.getLogger("panjan.audio.tts")


class TextToSpeech:
    def __init__(self, voice: str):
        self.voice = Path(voice)
        self._piper = None

    def _ensure_voice(self):
        if self._piper is not None:
            return
        try:
            from piper.voice import PiperVoice  # type: ignore
        except ImportError:
            self._piper = False  # sentinel: piper unavailable, use fallback
            return
        if not self.voice.exists():
            log.warning("Piper voice %s not found; using system TTS fallback", self.voice)
            self._piper = False
            return
        self._piper = PiperVoice.load(str(self.voice))

    def speak(self, text: str) -> None:
        if not text:
            return
        log.info("Speaking: %r", text)
        self._ensure_voice()
        if self._piper:
            self._speak_piper(text)
        else:
            self._speak_fallback(text)

    def synthesize_to_file(self, text: str, path: str) -> None:
        """Write speech to a WAV file instead of playing it (no speaker needed)."""
        self._ensure_voice()
        if self._piper:
            import wave

            chunks = list(self._piper.synthesize(text))  # type: ignore
            if not chunks:
                return
            with wave.open(str(path), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(self._piper.config.sample_rate)  # type: ignore
                for chunk in chunks:
                    wf.writeframes(chunk.audio_int16_bytes)
        else:
            self._synth_fallback_to_file(text, path)
        log.info("Wrote speech to %s", path)

    def _synth_fallback_to_file(self, text: str, path: str) -> None:
        if shutil.which("espeak-ng") or shutil.which("espeak"):
            cmd = "espeak-ng" if shutil.which("espeak-ng") else "espeak"
            subprocess.run([cmd, "-v", "pl", "-w", str(path), text], check=False)
        elif shutil.which("say"):  # macOS
            subprocess.run(["say", "-o", str(path),
                            "--data-format=LEI16@22050", text], check=False)
        else:
            raise RuntimeError("No TTS engine available to write a WAV file.")

    def _speak_piper(self, text: str) -> None:
        import numpy as np  # type: ignore
        import sounddevice as sd  # type: ignore

        chunks = [np.frombuffer(a.audio_int16_bytes, dtype=np.int16)
                  for a in self._piper.synthesize(text)]  # type: ignore
        if not chunks:
            return
        audio = np.concatenate(chunks)
        sample_rate = self._piper.config.sample_rate  # type: ignore
        sd.play(audio, samplerate=sample_rate)
        sd.wait()

    def _speak_fallback(self, text: str) -> None:
        """Use macOS `say` or Linux `espeak` (Polish) so the scaffold talks out of the box."""
        if shutil.which("say"):  # macOS — "Zosia" is the Polish system voice
            check = subprocess.run(["say", "-v", "?"], capture_output=True, text=True)
            voice = ["-v", "Zosia"] if "Zosia" in check.stdout else []
            subprocess.run(["say", *voice, text], check=False)
        elif shutil.which("espeak-ng") or shutil.which("espeak"):
            cmd = "espeak-ng" if shutil.which("espeak-ng") else "espeak"
            subprocess.run([cmd, "-v", "pl", text], check=False)
        else:
            log.warning("No TTS engine available; printing instead: %s", text)
