"""Dowcip"""

from __future__ import annotations

from panjan.skills.base import Skill, SkillContext, SkillResult


class DowcipSkill(Skill):
    name = "dowcip"
    description = "Dowcip"
    examples = ['rozśmieszyć', 'zabaw mnie', 'opowiedz kawał']

    def can_handle(self, text: str) -> float:
        lowered = text.lower()
        return 1.0 if any(e.lower() in lowered for e in self.examples) else 0.0

    def handle(self, text: str, ctx: SkillContext) -> SkillResult:
        # TODO: implement your logic here.
        return SkillResult.speak("New skill.")
