# Simulates the Raspberry Pi software environment (Debian + the same deps).
# On an Apple Silicon Mac this even matches the Pi's arm64 CPU architecture.
# Note: live microphone/speaker are NOT available inside Docker on macOS — use
# `--voice-demo` / `--transcribe` to exercise the audio engines from files.
FROM python:3.12-slim-bookworm

# Native libs the audio engines need (PortAudio for sounddevice, build tools).
RUN apt-get update && apt-get install -y --no-install-recommends \
        portaudio19-dev \
        libsndfile1 \
        build-essential \
        ca-certificates \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install deps first for better layer caching.
COPY requirements.txt requirements-audio.txt ./
# Skip openwakeword in the container: it requires tflite-runtime (no wheel for
# generic Linux here) and wake-word detection needs a mic Docker can't provide.
# It stays in requirements-audio.txt for the real Pi, where ARM wheels exist.
RUN grep -v '^openwakeword' requirements-audio.txt > requirements-docker.txt \
    && pip install --no-cache-dir -r requirements.txt -r requirements-docker.txt

COPY . .

EXPOSE 8080

# Default to the web UI; the voice loop needs hardware Docker can't provide.
CMD ["python", "run.py", "--web-only"]
