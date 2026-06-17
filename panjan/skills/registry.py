"""Skill discovery, hot-reload, and routing.

The registry scans the configured directories for ``Skill`` subclasses, loads
them, and picks the best one for a given utterance. Files are reloaded when they
change on disk so the web UI can add/edit skills without a restart.
"""

from __future__ import annotations

import importlib.util
import inspect
import logging
import sys
from pathlib import Path

from panjan.skills.base import Skill

log = logging.getLogger("panjan.skills")


class SkillRegistry:
    def __init__(self, dirs: list[str], route_threshold: float = 0.5):
        self.dirs = [Path(d) for d in dirs]
        self.route_threshold = route_threshold
        # name -> (Skill instance, source file, mtime)
        self._skills: dict[str, tuple[Skill, Path, float]] = {}
        for d in self.dirs:
            d.mkdir(parents=True, exist_ok=True)

    # --- discovery ---------------------------------------------------------
    def load_all(self) -> None:
        self._skills.clear()
        for directory in self.dirs:
            for file in sorted(directory.glob("*.py")):
                if file.name.startswith("_"):
                    continue
                self._load_file(file)
        log.info("Loaded %d skill(s): %s", len(self._skills), ", ".join(self.names))

    def reload_if_changed(self) -> bool:
        """Reload any skill whose source file changed. Returns True if anything
        changed (including new or deleted files)."""
        changed = False
        seen_files: set[Path] = set()
        for directory in self.dirs:
            for file in directory.glob("*.py"):
                if file.name.startswith("_"):
                    continue
                seen_files.add(file)
                mtime = file.stat().st_mtime
                existing = next(
                    (m for m in self._skills.values() if m[1] == file), None
                )
                if existing is None or existing[2] != mtime:
                    self._load_file(file)
                    changed = True
        # Drop skills whose file disappeared.
        for name, (_, src, _) in list(self._skills.items()):
            if src not in seen_files:
                del self._skills[name]
                changed = True
        return changed

    def _load_file(self, file: Path) -> None:
        mod_name = f"panjan_skill_{file.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, file)
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)  # type: ignore[union-attr]
        except Exception:  # a broken skill must not crash the assistant
            log.exception("Failed to load skill file %s", file)
            return

        mtime = file.stat().st_mtime
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if issubclass(obj, Skill) and obj is not Skill and obj.__module__ == mod_name:
                try:
                    instance = obj()
                except Exception:
                    log.exception("Failed to instantiate skill %s", obj.__name__)
                    continue
                self._skills[instance.name] = (instance, file, mtime)

    # --- access ------------------------------------------------------------
    @property
    def names(self) -> list[str]:
        return list(self._skills)

    def all(self) -> list[Skill]:
        return [s for (s, _, _) in self._skills.values()]

    def source_path(self, name: str) -> Path | None:
        entry = self._skills.get(name)
        return entry[1] if entry else None

    def set_enabled(self, name: str, enabled: bool) -> bool:
        entry = self._skills.get(name)
        if not entry:
            return False
        entry[0].enabled = enabled
        return True

    # --- routing -----------------------------------------------------------
    def route(self, text: str) -> tuple[Skill | None, float]:
        """Return the best-scoring enabled skill for ``text`` (or None)."""
        best: Skill | None = None
        best_score = 0.0
        for skill in self.all():
            if not skill.enabled:
                continue
            try:
                score = float(skill.can_handle(text))
            except Exception:
                log.exception("can_handle failed for skill %s", skill.name)
                continue
            if score > best_score:
                best, best_score = skill, score
        if best is not None and best_score >= self.route_threshold:
            return best, best_score
        return None, best_score
