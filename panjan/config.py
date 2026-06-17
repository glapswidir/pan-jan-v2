"""Configuration loading.

Reads ``config.yaml`` from the project root into a plain, attribute-friendly
object. Kept deliberately tiny — no validation framework — so the scaffold has
no surprising dependencies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config.yaml"


class Config(dict):
    """A dict that also supports attribute access and nested resolution.

    ``cfg.llm.model`` and ``cfg["llm"]["model"]`` are equivalent. Missing keys
    raise ``KeyError`` so typos fail loudly instead of silently returning None.
    """

    def __getattr__(self, item: str) -> Any:
        try:
            value = self[item]
        except KeyError as exc:  # pragma: no cover - trivial
            raise AttributeError(item) from exc
        return Config(value) if isinstance(value, dict) else value

    def path(self, key: str) -> Path:
        """Resolve a config value as a path relative to the project root."""
        return (ROOT / self[key]).resolve()


def load(path: str | Path | None = None) -> Config:
    path = Path(path) if path else DEFAULT_CONFIG_PATH
    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return Config(data)
