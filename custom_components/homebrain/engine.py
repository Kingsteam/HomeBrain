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


def kantenbeitrag(p: float | None, punkte: float, punkte_nein: float = 0.0) -> float:
    """Was eine gewichtete Kante beiträgt.

    `p` ist, wie sicher die Quelle zutrifft (0-1; Entitäten und Merkmale 0 oder 1,
    Schlüsse ihre Wahrscheinlichkeit). Bei p = 1 zählt `punkte`, bei p = 0
    `punkte_nein`, dazwischen anteilig nach Deutlichkeit; bei 50 % zählt nichts.
    """
    if p is None:
        return 0.0
    deutlich = abs(2.0 * p - 1.0)
    return deutlich * (punkte if p >= 0.5 else punkte_nein)


def staerkste_je_gruppe(werte: list[tuple[str | None, float]]) -> list[bool]:
    """Welche Beiträge zählen: ohne Gruppe alle, je Gruppe nur der betragsmäßig stärkste."""
    beste: dict[str, int] = {}
    for i, (gruppe, punkte) in enumerate(werte):
        if gruppe is not None and (gruppe not in beste or abs(punkte) > abs(werte[beste[gruppe]][1])):
            beste[gruppe] = i
    return [g is None or beste[g] == i for i, (g, _) in enumerate(werte)]


@dataclass
class Beitrag:
    """Ein Hinweis und was er gerade beiträgt."""

    hinweis: Hinweis
    trifft_zu: bool | None  # None = weiß nicht (Quelle nicht verfügbar)
    punkte: float  # 0, wenn er nicht zutrifft oder unbekannt ist
    gezaehlt: bool = True  # False: ein stärkerer Hinweis seiner Gruppe zählt statt ihm
    ist_daten: bool = True  # False: Gewohnheit (zählt Punkte, aber nicht als „Daten vorhanden“)
    # Kanten mit Voraussetzung (nur_wenn): wie weit sie gilt (0-1) und ob die Kante deshalb ruht
    anteil: float = 1.0
    ruht: bool = False


@dataclass
class Ergebnis:
    """Die Rechnung für eine Frage zu einem Zeitpunkt."""

    punkte: float
    wahrscheinlichkeit: float
    daten_ok: bool
    beitraege: list[Beitrag]
    grund_fest: str | None = None  # nach einem Neustart: der gesicherte Grund, bis neu gerechnet ist

    def grund(self, frage: Frage, antwort: bool) -> str:
        """Klartext: die stärksten Hinweise in Richtung der Antwort."""
        if self.grund_fest is not None:
            return self.grund_fest
        if not self.daten_ok:
            fehlend = [
                b.hinweis.name for b in self.beitraege if b.trifft_zu is None and b.ist_daten and not b.ruht
            ]
            text = "Zu wenige Hinweise"
            if fehlend:
                text += ": " + ", ".join(fehlend[:3]) + " nicht verfügbar"
            return text
        zaehlen = [b for b in self.beitraege if b.punkte and b.gezaehlt]
        zaehlen.sort(key=lambda b: b.punkte if antwort else -b.punkte, reverse=True)
        teile = [f"{b.hinweis.name} ({b.punkte:+g})" for b in zaehlen[:3]]
        if not teile:
            return f"Keine Hinweise treffen zu, Grundannahme {frage.startwert:+g}"
        return ", ".join(teile)


def rechne(frage: Frage, beitraege: list[Beitrag]) -> Ergebnis:
    """Startwert plus Punkte aller zutreffenden Hinweise (je Gruppe nur der stärkste)."""
    for b, zaehlt in zip(
        beitraege, staerkste_je_gruppe([(b.hinweis.gruppe, b.punkte) for b in beitraege]), strict=True
    ):
        b.gezaehlt = zaehlt
    punkte = frage.startwert + sum(b.punkte for b in beitraege if b.gezaehlt)
    bekannt = sum(1 for b in beitraege if b.trifft_zu is not None and b.ist_daten)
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
            return prozent >= frage.grenze_nein
        return prozent >= frage.grenze_ja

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
        if (jetzt - self.kandidat_seit).total_seconds() >= frage.wartezeit(ziel):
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
        rest = frage.wartezeit(self.kandidat) - (jetzt - self.kandidat_seit).total_seconds()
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
