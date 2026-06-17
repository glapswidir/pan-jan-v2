"""Audio I/O: wake word, speech-to-text, text-to-speech.

Each module imports its heavy native dependency lazily and raises a clear error
only when actually used, so the package imports fine on a machine without audio
hardware (e.g. for web-only skill development).
"""
