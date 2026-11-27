"""Rechenkern: Punkte addieren, Wahrscheinlichkeit, Ja/Nein mit Hysterese.

Ohne Home Assistant, damit er sich direkt testen lässt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import math

from .regelwerk import Frage, Hinweis


def wahrscheinlichkeit(punkte: float) -> float:
    """Punkte (Log-Odds) in Wahrscheinlichkeit 0-1 umrechnen."""
    if punkte > 50:
        return 1.0
    if punkte < -50:
        return 0.0
    return 1.0 / (1.0 + math.exp(-punkte))


@dataclass
class Beitrag:
    """Ein Hinweis und was er gerade beiträgt."""

    hinweis: Hinweis
    trifft_zu: bool | None  # None = weiß nicht (Quelle nicht verfügbar)
    punkte: float  # 0, wenn er nicht zutrifft oder unbekannt ist


@dataclass
class Ergebnis:
    """Die Rechnung für eine Frage zu einem Zeitpunkt."""

    punkte: float
    wahrscheinlichkeit: float
    daten_ok: bool
    beitraege: list[Beitrag]

    def grund(self, frage: Frage, antwort: bool) -> str:
        """Klartext: die stärksten Hinweise in Richtung der Antwort."""
        if not self.daten_ok:
            fehlend = [b.hinweis.name for b in self.beitraege if b.trifft_zu is None]
            text = "Zu wenige Hinweise"
            if fehlend:
                text += ": " + ", ".join(fehlend[:3]) + " nicht verfügbar"
            return text
        zaehlen = [b for b in self.beitraege if b.punkte]
        zaehlen.sort(key=lambda b: b.punkte if antwort else -b.punkte, reverse=True)
        teile = [f"{b.hinweis.name} ({b.punkte:+g})" for b in zaehlen[:3]]
        if not teile:
            return f"Keine Hinweise treffen zu, Grundannahme {frage.startwert:+g}"
        return ", ".join(teile)


def rechne(frage: Frage, beitraege: list[Beitrag]) -> Ergebnis:
    """Startwert plus Punkte aller zutreffenden Hinweise."""
    punkte = frage.startwert + sum(b.punkte for b in beitraege)
    bekannt = sum(1 for b in beitraege if b.trifft_zu is not None)
    daten_ok = bekannt >= frage.mindest_hinweise
    return Ergebnis(
        punkte=punkte,
        wahrscheinlichkeit=wahrscheinlichkeit(punkte),
        daten_ok=daten_ok,
        beitraege=beitraege,
    )


@dataclass
class Antwortzustand:
    """Merkt sich die Antwort einer Frage und wendet Hysterese und Mindestdauer an."""

    antwort: bool
    seit: datetime
    kandidat: bool | None = None
    kandidat_seit: datetime | None = None
    letzte: Ergebnis | None = field(default=None, repr=False)

    def ziel(self, frage: Frage, ergebnis: Ergebnis) -> bool:
        """Welche Antwort sich aus dem Ergebnis ergibt (ohne Mindestdauer)."""
        if not ergebnis.daten_ok:
            return frage.vorgabe_ohne_daten
        prozent = ergebnis.wahrscheinlichkeit * 100
        if self.antwort:
            return prozent >= frage.kippen_nein
        return prozent >= frage.kippen_ja

    def aktualisiere(self, frage: Frage, ergebnis: Ergebnis, jetzt: datetime) -> bool:
        """Neues Ergebnis einrechnen. Gibt True zurück, wenn sich die Antwort ändert."""
        self.letzte = ergebnis
        ziel = self.ziel(frage, ergebnis)
        if ziel == self.antwort:
            self.kandidat = None
            self.kandidat_seit = None
            return False
        if self.kandidat != ziel:
            self.kandidat = ziel
            self.kandidat_seit = jetzt
        assert self.kandidat_seit is not None
        if (jetzt - self.kandidat_seit).total_seconds() >= frage.mindestdauer_s:
            self.antwort = ziel
            self.seit = jetzt
            self.kandidat = None
            self.kandidat_seit = None
            return True
        return False

    def faellig_in(self, frage: Frage, jetzt: datetime) -> float | None:
        """Sekunden, bis ein wartender Kandidat seine Mindestdauer erreicht."""
        if self.kandidat is None or self.kandidat_seit is None:
            return None
        rest = frage.mindestdauer_s - (jetzt - self.kandidat_seit).total_seconds()
        return max(rest, 0.0)

    @staticmethod
    def sicherheit(antwort: bool, ergebnis: Ergebnis) -> float:
        """Wie sicher die gegebene Antwort ist (0,5-1). Ohne Daten 0,5.

        Liegt die Wahrscheinlichkeit wegen der Hysterese gerade auf der
        anderen Seite, ist die Sicherheit 0,5 (unentschieden), nie weniger.
        """
        if not ergebnis.daten_ok:
            return 0.5
        p = ergebnis.wahrscheinlichkeit
        return max(0.5, p if antwort else 1.0 - p)
