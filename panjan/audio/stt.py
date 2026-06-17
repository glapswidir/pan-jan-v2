"""Speech-to-text — two interchangeable engines (selected by ``stt.engine``):

* ``whisper`` — faster-whisper; much more accurate for Polish. Records an
  utterance, then transcribes it. Downloads its model on first use.
* ``vosk`` — lighter streaming recogniser; lower accuracy but tiny and fast.

Both expose ``listen(start_timeout=None)`` and ``transcribe_file(path)``.
``listen`` returns ``""`` if nothing was said within ``start_timeout`` seconds —
the conversation loop uses that to fall back to sleep.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

log = logging.getLogger("panjan.audio.stt")


def create_stt(cfg):
    """Build the configured STT engine."""
    engine = cfg.stt.get("engine", "vosk")
    if engine == "whisper":
        return WhisperSTT(
            model_size=cfg.stt.get("whisper_model", "small"),
            language=cfg.stt.get("language", "pl"),
            compute_type=cfg.stt.get("whisper_compute_type", "int8"),
            sample_rate=cfg.stt.sample_rate,
            silence_timeout=cfg.stt.silence_timeout,
            max_seconds=cfg.stt.max_seconds,
            vad_aggressiveness=cfg.stt.get("vad_aggressiveness", 2),
        )
    return VoskSTT(
        model_path=str(cfg.stt.vosk_model_path),
        sample_rate=cfg.stt.sample_rate,
        silence_timeout=cfg.stt.silence_timeout,
        max_seconds=cfg.stt.max_seconds,
    )


def _record_utterance(sample_rate: int, silence_timeout: float, max_seconds: float,
                      start_timeout: float | None = None, vad_aggressiveness: int = 2):
    """Capture one spoken utterance with voice-activity detection + pre-roll.

    Uses WebRTC VAD when available (much more reliable), else an energy fallback.
    Keeps ~0.3 s of audio *before* speech is detected so the first word isn't
    clipped — the single biggest cause of bad transcriptions.

    Returns a float32 numpy array in [-1, 1], or ``None`` if no speech began
    within ``start_timeout`` seconds.
    """
    import collections
    import queue

    import numpy as np  # type: ignore
    import sounddevice as sd  # type: ignore

    try:
        import webrtcvad  # type: ignore
        vad = webrtcvad.Vad(vad_aggressiveness)
    except Exception:
        vad = None
        log.info("webrtcvad not available — using energy VAD (less reliable).")

    frame_ms = 30
    block = int(sample_rate * frame_ms / 1000)  # 480 samples @16k
    frame_dur = frame_ms / 1000.0
    preroll_frames = int(0.3 / frame_dur)

    q: "queue.Queue[bytes]" = queue.Queue()

    def callback(indata, frames, time_, status):  # noqa: ARG001
        q.put(bytes(indata))

    preroll: "collections.deque[bytes]" = collections.deque(maxlen=preroll_frames)
    voiced: list[bytes] = []
    calib: list[float] = []
    ambient = 0.0
    triggered = False
    silence = 0.0
    elapsed = 0.0

    def is_speech(data: bytes) -> bool:
        nonlocal ambient
        if vad is not None:
            try:
                return vad.is_speech(data, sample_rate)
            except Exception:
                pass
        arr = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        rms = float(np.sqrt(np.mean(np.square(arr))))
        if len(calib) < preroll_frames:
            calib.append(rms)
            ambient = sum(calib) / len(calib)
            return False
        return rms >= max(ambient * 3.0, 300.0)

    with sd.RawInputStream(samplerate=sample_rate, blocksize=block, dtype="int16",
                           channels=1, callback=callback):
        while elapsed < max_seconds:
            data = q.get()
            elapsed += frame_dur
            speech = is_speech(data)
            if not triggered:
                preroll.append(data)
                if speech:
                    triggered = True
                    voiced.extend(preroll)  # include the pre-roll audio
                    preroll.clear()
                elif start_timeout is not None and elapsed >= start_timeout:
                    return None  # nobody started talking
            else:
                voiced.append(data)
                if speech:
                    silence = 0.0
                else:
                    silence += frame_dur
                    if silence >= silence_timeout:
                        break

    if not triggered or not voiced:
        return None
    raw = b"".join(voiced)
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return audio


class WhisperSTT:
    def __init__(self, model_size: str = "small", language: str = "pl",
                 compute_type: str = "int8", sample_rate: int = 16000,
                 silence_timeout: float = 1.0, max_seconds: float = 15.0,
                 vad_aggressiveness: int = 2):
        self.model_size = model_size
        self.language = language
        self.compute_type = compute_type
        self.sample_rate = sample_rate
        self.silence_timeout = silence_timeout
        self.max_seconds = max_seconds
        self.vad_aggressiveness = vad_aggressiveness
        self._model = None
        self._lock = threading.Lock()

    def _ensure_model(self):
        # Lock so a background warm-up and a real listen() don't both load it.
        with self._lock:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel  # type: ignore
            except ImportError as exc:  # pragma: no cover
                raise RuntimeError(
                    "faster-whisper not installed. Run: pip install faster-whisper "
                    "(or set stt.engine: vosk in config.yaml)."
                ) from exc
            log.info("Loading Whisper model %r (first run downloads it) ...",
                     self.model_size)
            self._model = WhisperModel(self.model_size, device="cpu",
                                       compute_type=self.compute_type)

    def listen(self, start_timeout: float | None = None) -> str:
        self._ensure_model()
        log.info("Listening for command ...")
        audio = _record_utterance(self.sample_rate, self.silence_timeout,
                                  self.max_seconds, start_timeout,
                                  self.vad_aggressiveness)
        if audio is None:
            return ""
        # We already trimmed to the utterance, so don't double-VAD. Disable
        # cross-segment conditioning to curb hallucinated repeats on short clips.
        segments, _ = self._model.transcribe(  # type: ignore
            audio, language=self.language, beam_size=5,
            vad_filter=False, condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments).strip()
        log.info("Heard: %r", text)
        return text

    def transcribe_file(self, path: str | Path) -> str:
        self._ensure_model()
        segments, _ = self._model.transcribe(  # type: ignore
            str(path), language=self.language, beam_size=5)
        text = " ".join(s.text.strip() for s in segments).strip()
        log.info("Transcribed %s -> %r", path, text)
        return text


class VoskSTT:
    def __init__(self, model_path: str, sample_rate: int = 16000,
                 silence_timeout: float = 1.2, max_seconds: float = 12.0):
        self.model_path = Path(model_path)
        self.sample_rate = sample_rate
        self.silence_timeout = silence_timeout
        self.max_seconds = max_seconds
        self._model = None

    def _ensure_model(self):
        if self._model is not None:
            return
        try:
            from vosk import Model  # type: ignore
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "vosk not installed. Run: pip install -r requirements-audio.txt"
            ) from exc
        if not self.model_path.exists():
            raise RuntimeError(
                f"Vosk model not found at {self.model_path}. "
                "Run: python -m panjan.setup_models"
            )
        self._model = Model(str(self.model_path))

    def transcribe_file(self, path: str | Path) -> str:
        """Transcribe a mono 16-bit PCM WAV file (no microphone needed)."""
        import wave

        from vosk import KaldiRecognizer  # type: ignore

        self._ensure_model()
        wf = wave.open(str(path), "rb")
        if wf.getnchannels() != 1 or wf.getsampwidth() != 2:
            raise RuntimeError("Expected a mono 16-bit PCM WAV file.")
        recognizer = KaldiRecognizer(self._model, wf.getframerate())
        parts: list[str] = []
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if recognizer.AcceptWaveform(data):
                parts.append(json.loads(recognizer.Result()).get("text", ""))
        parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
        result = " ".join(p for p in parts if p).strip()
        log.info("Transcribed %s -> %r", path, result)
        return result

    def listen(self, start_timeout: float | None = None) -> str:
        """Capture one utterance and return the transcribed text."""
        import queue

        import sounddevice as sd  # type: ignore
        from vosk import KaldiRecognizer  # type: ignore

        self._ensure_model()
        recognizer = KaldiRecognizer(self._model, self.sample_rate)
        recognizer.SetWords(False)

        q: "queue.Queue[bytes]" = queue.Queue()

        def callback(indata, frames, time_, status):  # noqa: ARG001
            q.put(bytes(indata))

        blocksize = int(self.sample_rate * 0.1)  # 100ms chunks
        silence_chunks = 0
        max_silence = int(self.silence_timeout / 0.1)
        max_chunks = int(self.max_seconds / 0.1)
        start_chunks = int(start_timeout / 0.1) if start_timeout else None
        spoke = False
        text_parts: list[str] = []

        log.info("Listening for command ...")
        with sd.RawInputStream(samplerate=self.sample_rate, blocksize=blocksize,
                               dtype="int16", channels=1, callback=callback):
            for i in range(max_chunks):
                data = q.get()
                if recognizer.AcceptWaveform(data):
                    part = json.loads(recognizer.Result()).get("text", "")
                    if part:
                        text_parts.append(part)
                partial = json.loads(recognizer.PartialResult()).get("partial", "")
                if partial:
                    spoke = True
                    silence_chunks = 0
                elif spoke:
                    silence_chunks += 1
                    if silence_chunks >= max_silence:
                        break
                elif start_chunks is not None and i >= start_chunks:
                    return ""  # nobody started talking within start_timeout

        final = json.loads(recognizer.FinalResult()).get("text", "")
        if final:
            text_parts.append(final)
        result = " ".join(p for p in text_parts if p).strip()
        log.info("Heard: %r", result)
        return result
