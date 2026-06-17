"""The Skill API.

A skill is a small Python class that decides whether it can answer an utterance
(``can_handle``) and, if so, produces a reply (``handle``). Skills are plain
objects with no framework magic so they're easy to write and test.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # avoid import cycle / heavy imports at runtime
    from panjan.llm.client import LLMClient


@dataclass
class SkillContext:
    """Everything a skill might need beyond the raw text.

    Passed to ``Skill.handle``. Extend freely as the assistant grows.
    """

    text: str
    llm: "LLMClient | None" = None
    config: Any = None
    history: list[dict] = field(default_factory=list)


@dataclass
class SkillResult:
    """What a skill returns: text to speak plus optional metadata."""

    reply: str
    # If False, the assistant stays "awake" and listens again immediately
    # (useful for follow-up questions).
    end_conversation: bool = True
    data: dict = field(default_factory=dict)

    @classmethod
    def speak(cls, reply: str, **kw) -> "SkillResult":
        return cls(reply=reply, **kw)


class Skill:
    """Base class for all skills.

    Subclass and override :meth:`can_handle` and :meth:`handle`. The class-level
    metadata is what the web UI displays and what the LLM router reasons about.
    """

    name: str = "unnamed"
    description: str = ""
    # Example phrases — shown in the UI and used to help the LLM route.
    examples: list[str] = []
    # Set False from the web UI to disable without deleting.
    enabled: bool = True

    # --- routing -----------------------------------------------------------
    def can_handle(self, text: str) -> float:
        """Return a confidence score in [0, 1] that this skill should answer.

        The default matches any of ``examples`` as a substring/keyword. Override
        for regex, NLP, or always-on behaviour.
        """
        lowered = text.lower()
        for example in self.examples:
            if example.lower() in lowered:
                return 1.0
        return 0.0

    # --- behaviour ---------------------------------------------------------
    def handle(self, text: str, ctx: SkillContext) -> SkillResult:  # pragma: no cover
        raise NotImplementedError

    # --- helpers -----------------------------------------------------------
    @staticmethod
    def matches_any(text: str, patterns: list[str]) -> bool:
        """Regex helper for ``can_handle`` overrides."""
        return any(re.search(p, text, re.IGNORECASE) for p in patterns)
