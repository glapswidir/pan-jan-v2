"""Wake-word detection.

Two interchangeable engines (selected by ``wakeword.engine`` in config):

* ``openwakeword`` — neural spotter; very low CPU, but the bundled models are
  English ("hey_jarvis", "alexa", ...). Custom phrases need a trained ``.onnx``.
* ``vosk`` — reuses the Vosk speech model you already have to spot ANY phrase
  (e.g. a Polish "Janie") with no training. Slightly more CPU, but it just works.

Both block until the wake word is heard and expose the same interface
(``ensure_available`` / ``wait_for_wake``).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger("panjan.audio.wakeword")


def create_detector(cfg, stt_model_path: str):
    """Build the configured wake-word detector."""
    engine = cfg.wakeword.get("engine", "openwakeword")
    if engine == "vosk":
        return VoskWakeWord(
            model_path=stt_model_path,
            phrase=cfg.wakeword.get("phrase", "janie"),
            sample_rate=cfg.stt.sample_rate,
        )
    return WakeWordDetector(
        model=cfg.wakeword.model,
        threshold=cfg.wakeword.threshold,
        sample_rate=cfg.stt.sample_rate,
    )


class WakeWordDetector:
    def __init__(self, model: str = "hey_jarvis", threshold: float = 0.5,
                 sample_rate: int = 16000):
        self.model_name = model
        self.threshold = threshold
        self.sample_rate = sample_rate
        self._model = None

    def _ensure_model(self):
        if self._model is not None:
            return
        try:
            import openwakeword.utils  # type: ignore
            from openwakeword.model import Model  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "openwakeword not installed. Run: pip install -r requirements-audio.txt"
            ) from exc
        # Make sure the pretrained models are downloaded.
        try:
            openwakeword.utils.download_models()
        except Exception:  # offline / already present
            pass
        # Prefer ONNX: onnxruntime is always installed, while tflite-runtime
        # often isn't (e.g. on macOS / Python 3.12).
        self._model = Model(wakeword_models=[self.model_name],
                            inference_framework="onnx")

    def ensure_available(self) -> bool:
        """Try to initialise the wake-word model; return False (with a warning)
        instead of raising if it can't (e.g. no tflite/onnx on this platform)."""
        try:
            self._ensure_model()
            return True
        except Exception as exc:
            log.warning("Wake word unavailable: %s", exc)
            return False

    def wait_for_wake(self) -> None:
        """Block until the wake word is detected."""
        import numpy as np  # type: ignore
        import sounddevice as sd  # type: ignore

        self._ensure_model()
        # openWakeWord expects 80ms frames of 16kHz int16 audio.
        frame = int(self.sample_rate * 0.08)
        log.info("Listening for wake word %r ...", self.model_name)
        with sd.InputStream(samplerate=self.sample_rate, channels=1,
                            dtype="int16", blocksize=frame) as stream:
            while True:
                audio, _ = stream.read(frame)
                scores = self._model.predict(np.squeeze(audio))  # type: ignore
                if any(s >= self.threshold for s in scores.values()):
                    log.info("Wake word detected")
                    self._model.reset()  # type: ignore
                    return


class VoskWakeWord:
    """Wake-word spotting using the Vosk speech model (any phrase, no training).

    Uses a grammar restricted to the wake phrase (plus ``[unk]``) so recognition
    is fast and accurate for that single word.
    """

    def __init__(self, model_path: str, phrase: str = "janie",
                 sample_rate: int = 16000):
        self.model_path = Path(model_path)
        self.phrase = phrase.lower().strip()
        self.sample_rate = sample_rate
        self._model = None
        # Restricting the grammar to the phrase makes spotting cheap + reliable.
        self._grammar = json.dumps([self.phrase, "[unk]"], ensure_ascii=False)

    def _ensure_model(self):
        if self._model is not None:
            return
        from vosk import Model  # type: ignore

        if not self.model_path.exists():
            raise RuntimeError(
                f"Vosk model not found at {self.model_path}. "
                "Run: python -m panjan.setup_models"
            )
        self._model = Model(str(self.model_path))

    def ensure_available(self) -> bool:
        try:
            import vosk  # noqa: F401
            self._ensure_model()
            return True
        except Exception as exc:
            log.warning("Wake word (vosk) unavailable: %s", exc)
            return False

    def wait_for_wake(self) -> None:
        import queue

        import sounddevice as sd  # type: ignore
        from vosk import KaldiRecognizer  # type: ignore

        self._ensure_model()
        recognizer = KaldiRecognizer(self._model, self.sample_rate, self._grammar)
        q: "queue.Queue[bytes]" = queue.Queue()

        def callback(indata, frames, time_, status):  # noqa: ARG001
            q.put(bytes(indata))

        block = int(self.sample_rate * 0.1)  # 100ms
        log.info("Listening for wake word %r (vosk) ...", self.phrase)
        with sd.RawInputStream(samplerate=self.sample_rate, blocksize=block,
                               dtype="int16", channels=1, callback=callback):
            while True:
                data = q.get()
                if recognizer.AcceptWaveform(data):
                    text = json.loads(recognizer.Result()).get("text", "")
                else:
                    text = json.loads(recognizer.PartialResult()).get("partial", "")
                if self.phrase in text.split():
                    log.info("Wake word detected")
                    recognizer.Reset()
                    return
