"""Wymienia, co asystent potrafi — czyta rejestr skilli w czasie działania."""

from __future__ import annotations

from panjan.skills.base import Skill, SkillContext, SkillResult


class HelpSkill(Skill):
    name = "pomoc"
    description = "Wymienia dostępne umiejętności."
    examples = ["pomoc", "co potrafisz", "co umiesz", "lista umiejętności"]

    def can_handle(self, text: str) -> float:
        return 1.0 if self.matches_any(
            text, [r"\bpomoc\b", r"co potrafisz", r"co umiesz", r"lista umiej"]
        ) else 0.0

    def handle(self, text: str, ctx: SkillContext) -> SkillResult:
        from panjan.skills.registry import SkillRegistry  # lokalny import, brak cyklu

        if ctx.config is None:
            return SkillResult.speak(
                "Waszmość, umiem czas oznajmić, klepsydrę nastawić i dyskursu dotrzymać."
            )
        reg = SkillRegistry(list(ctx.config.skills.dirs))
        reg.load_all()
        opisy = [s.description or s.name for s in reg.all() if s.enabled]
        listing = "; ".join(opisy)
        return SkillResult.speak(f"Otóż, mościpanie, oto usługi moje: {listing}")
