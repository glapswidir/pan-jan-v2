"""Ustawia prosty minutnik (odliczanie), np. „ustaw minutnik na pięć minut”.

Pokazuje skill, który robi pracę w tle i wyciąga argumenty z wypowiedzi. Czas
można podać cyframi ("5") albo słownie ("pięć", "dwadzieścia") — model mowy Vosk
zwykle zapisuje liczby słownie.
"""

from __future__ import annotations

import re
import threading

from panjan.skills.base import Skill, SkillContext, SkillResult

# Jednostki -> sekundy. Klucze to rdzenie, dopasowywane przez startswith.
_JEDNOSTKI = {
    "sekund": 1, "sekun": 1,
    "minut": 60,
    "godzin": 3600,
}

# Polskie liczebniki 0–60 (na tyle, ile potrzeba dla minutnika).
_LICZBY = {
    "zero": 0, "jeden": 1, "jedną": 1, "jedna": 1, "dwa": 2, "dwie": 2, "trzy": 3,
    "cztery": 4, "pięć": 5, "sześć": 6, "siedem": 7, "osiem": 8, "dziewięć": 9,
    "dziesięć": 10, "jedenaście": 11, "dwanaście": 12, "trzynaście": 13,
    "czternaście": 14, "piętnaście": 15, "szesnaście": 16, "siedemnaście": 17,
    "osiemnaście": 18, "dziewiętnaście": 19, "dwadzieścia": 20, "trzydzieści": 30,
    "czterdzieści": 40, "pięćdziesiąt": 50, "sześćdziesiąt": 60,
}


def _parse_amount(text: str) -> int | None:
    """Zwraca liczbę z tekstu: najpierw cyfry, potem suma słów (np. „dwadzieścia pięć”)."""
    digits = re.search(r"\d+", text)
    if digits:
        return int(digits.group())
    total = 0
    found = False
    for word in re.findall(r"[a-ząćęłńóśźż]+", text.lower()):
        if word in _LICZBY:
            total += _LICZBY[word]
            found = True
    return total if found else None


def _odmiana(amount: int, unit_seconds: int) -> str:
    """Poprawna polska forma jednostki dla danej liczby."""
    if unit_seconds == 1:
        formy = ("sekundę", "sekundy", "sekund")
    elif unit_seconds == 60:
        formy = ("minutę", "minuty", "minut")
    else:
        formy = ("godzinę", "godziny", "godzin")
    if amount == 1:
        return formy[0]
    last, last_two = amount % 10, amount % 100
    if 2 <= last <= 4 and not (12 <= last_two <= 14):
        return formy[1]
    return formy[2]


class TimerSkill(Skill):
    name = "minutnik"
    description = "Ustawia minutnik, np. „ustaw minutnik na pięć minut”."
    examples = ["ustaw minutnik", "minutnik na", "włącz odliczanie"]

    def can_handle(self, text: str) -> float:
        lowered = text.lower()
        return 1.0 if "minutnik" in lowered or "odliczani" in lowered else 0.0

    def handle(self, text: str, ctx: SkillContext) -> SkillResult:
        lowered = text.lower()
        unit_seconds = next(
            (sec for root, sec in _JEDNOSTKI.items() if root in lowered), None
        )
        amount = _parse_amount(lowered)
        if not unit_seconds or not amount:
            return SkillResult.speak("Na jakże długo, waszmość, klepsydrę nastawić każesz?")

        seconds = amount * unit_seconds
        nazwa = _odmiana(amount, unit_seconds)

        def fire():
            print(f"\n⏰ Mościpanie! Czas {amount} {nazwa} wyszedł!\n")

        threading.Timer(seconds, fire).start()
        return SkillResult.speak(f"Zacnie! Klepsydrę nastawiam na {amount} {nazwa}.")
