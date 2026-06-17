"""Podaje aktualny czas i datę (po polsku)."""

from __future__ import annotations

from datetime import datetime

from panjan.skills.base import Skill, SkillContext, SkillResult

# Polish day names (Monday=0) and genitive month names ("5 czerwca").
_DNI = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
_MIESIACE = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca",
             "lipca", "sierpnia", "września", "października", "listopada", "grudnia"]


class TimeSkill(Skill):
    name = "czas"
    description = "Podaje aktualny czas i datę."
    examples = ["która godzina", "który mamy czas", "jaka jest data", "jaki jest dzień"]

    def can_handle(self, text: str) -> float:
        lowered = text.lower()
        # Don't steal timer requests like "minutnik na 2 godziny".
        if "minutnik" in lowered or "odliczani" in lowered:
            return 0.0
        if self.matches_any(text, [r"\bgodzin", r"\bczas\b", r"\bdat[ay]\b", r"\bdzie[ńn]\b"]):
            return 1.0
        return 0.0

    def handle(self, text: str, ctx: SkillContext) -> SkillResult:
        now = datetime.now()
        lowered = text.lower()
        if "dat" in lowered or "dzie" in lowered:
            dzien = _DNI[now.weekday()]
            return SkillResult.speak(
                f"Mościpanie, dziś mamy {dzien}, dnia {now.day} "
                f"{_MIESIACE[now.month - 1]} roku Pańskiego {now.year}."
            )
        return SkillResult.speak(f"Waszmość, zegar wskazuje godzinę {now:%H:%M}.")
