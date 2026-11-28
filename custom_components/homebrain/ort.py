"""Ortsfragen: In welchem Raum ist ein Mensch oder ein Tier gerade?

Rechnung ohne Home Assistant, damit sie sich direkt testen lässt. Der Kern
(core.py) wertet die Quellen aus und übergibt hier nur fertige Werte.

Ablauf je Ortsfrage:
1. Trifft eine „weg“-Bedingung zu, ist die Antwort „weg“.
2. Sonst bekommt jeder Raum Punkte: belegt/frei, Hinweise, Gedächtnis
   (zuletzt hier, nimmt mit der Halbwertszeit ab), Nachbarraum,
   Ausschluss (dort ist allein schon jemand anderes).
3. Dazu kommt die Möglichkeit „unbekannt“ mit 0 Punkten. Die Punkte werden
   in Wahrscheinlichkeiten umgerechnet (Softmax). Der beste Raum gewinnt,
   wenn er deutlich genug vorne liegt (Hysterese) und lange genug anliegt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import math

from .const import (
    ORT_AUSSCHLUSS_PUNKTE,
    ORT_BELEGT_PUNKTE,
    ORT_FREI_PUNKTE,
    ORT_GEDAECHTNIS_PUNKTE,
    ORT_MELDUNG_PUNKTE,
    ORT_MIN_WAHRSCHEINLICHKEIT,
    ORT_NACHBAR_PUNKTE,
    ORT_UNBEKANNT,
    ORT_WECHSEL_ABSTAND,
    ORT_WEG,
)


@dataclass
class RaumLage:
    """Was die Quellen gerade über einen Raum sagen."""

    raum: str
    name: str
    belegt: bool | None  # None = weiß nicht
    personen: int | None = None
    nachbarn: tuple[str, ...] = ()


@dataclass
class OrtBeitrag:
    """Ein Teil der Punkte eines Raums, mit Klartext."""

    name: str
    punkte: float


@dataclass
class OrtErgebnis:
    """Rechnung einer Ortsfrage zu einem Zeitpunkt."""

    ziel: str  # Raum-Kennung, ORT_WEG oder ORT_UNBEKANNT
    wahrscheinlichkeiten: dict[str, float]  # je Raum und ORT_UNBEKANNT
    beitraege: dict[str, list[OrtBeitrag]]
    daten_ok: bool
    weg_grund: str = ""

    def sicherheit(self, antwort: str) -> float:
        if antwort == ORT_WEG:
            return 0.9 if self.ziel == ORT_WEG else 0.5
        if not self.daten_ok:
            return 0.0
        return self.wahrscheinlichkeiten.get(antwort, 0.0)

    def grund(self, antwort: str, namen: dict[str, str]) -> str:
        if antwort == ORT_WEG:
            return self.weg_grund or "weg"
        if not self.daten_ok:
            return "Keine Raumdaten verfügbar"
        if antwort == ORT_UNBEKANNT:
            return "Kein Raum spricht deutlich dafür"
        teile = sorted(self.beitraege.get(antwort, []), key=lambda b: -abs(b.punkte))
        text = ", ".join(f"{b.name} ({b.punkte:+.1f})" for b in teile[:3] if b.punkte)
        return f"{namen.get(antwort, antwort)}: {text}" if text else namen.get(antwort, antwort)

    def kandidaten(self, namen: dict[str, str], anzahl: int = 3) -> list[dict[str, object]]:
        beste = sorted(self.wahrscheinlichkeiten.items(), key=lambda kv: -kv[1])[:anzahl]
        return [{"raum": k, "name": namen.get(k, k), "prozent": round(v * 100)} for k, v in beste]


@dataclass
class Gedaechtnis:
    """Wo das Wesen zuletzt war und wie frisch das ist."""

    raum: str | None = None
    zeit: datetime | None = None
    punkte: float = ORT_GEDAECHTNIS_PUNKTE  # höher nach einer Bestätigung

    def wert(self, jetzt: datetime, halbwertszeit_s: float) -> float:
        if self.raum is None or self.zeit is None:
            return 0.0
        alter = max(0.0, (jetzt - self.zeit).total_seconds())
        return self.punkte * 0.5 ** (alter / max(halbwertszeit_s, 1.0))

    def merke(self, raum: str, jetzt: datetime, punkte: float = ORT_GEDAECHTNIS_PUNKTE) -> None:
        self.raum, self.zeit, self.punkte = raum, jetzt, punkte

    def bestaetigt(self, raum: str, jetzt: datetime) -> None:
        self.merke(raum, jetzt, ORT_MELDUNG_PUNKTE)


def softmax(punkte: dict[str, float]) -> dict[str, float]:
    if not punkte:
        return {}
    hoch = max(punkte.values())
    e = {k: math.exp(v - hoch) for k, v in punkte.items()}
    summe = sum(e.values())
    return {k: v / summe for k, v in e.items()}


def rechne_ort(
    raeume: list[RaumLage],
    hinweise: dict[str, list[OrtBeitrag]],
    gedaechtnis: Gedaechtnis,
    jetzt: datetime,
    halbwertszeit_s: float,
    weg_grund: str | None = None,
    besetzt_von_anderen: dict[str, float] | None = None,
) -> OrtErgebnis:
    """Punkte je Raum und Wahrscheinlichkeiten.

    `hinweise`: zutreffende Hinweise je Raum. `besetzt_von_anderen`: Räume, in
    denen ein anderes Wesen (dessen Frage vorher gerechnet wurde) gerade sicher
    ist, mit dessen Sicherheit. `weg_grund`: gesetzt, wenn eine „weg“-Bedingung
    zutrifft.
    """
    if weg_grund:
        return OrtErgebnis(ORT_WEG, {}, {}, True, weg_grund)
    besetzt = besetzt_von_anderen or {}
    erinnert = gedaechtnis.wert(jetzt, halbwertszeit_s)
    nachbarn_vom_letzten: set[str] = set()
    for r in raeume:
        if r.raum == gedaechtnis.raum:
            nachbarn_vom_letzten = set(r.nachbarn)
    punkte: dict[str, float] = {}
    beitraege: dict[str, list[OrtBeitrag]] = {}
    for r in raeume:
        teile: list[OrtBeitrag] = []
        if r.belegt is True:
            teile.append(OrtBeitrag(f"{r.name} belegt", ORT_BELEGT_PUNKTE))
        elif r.belegt is False:
            teile.append(OrtBeitrag(f"{r.name} frei", ORT_FREI_PUNKTE))
        teile.extend(hinweise.get(r.raum, []))
        if r.raum == gedaechtnis.raum and erinnert > 0.05:
            teile.append(OrtBeitrag("zuletzt hier", erinnert))
        elif r.raum in nachbarn_vom_letzten and r.belegt:
            teile.append(OrtBeitrag("Nachbarraum", ORT_NACHBAR_PUNKTE))
        if r.raum in besetzt and (r.personen is None or r.personen <= 1):
            teile.append(OrtBeitrag("dort ist schon jemand anderes", ORT_AUSSCHLUSS_PUNKTE))
        punkte[r.raum] = sum(t.punkte for t in teile)
        beitraege[r.raum] = teile
    daten_ok = any(r.belegt is not None for r in raeume) or erinnert > 0.05
    punkte[ORT_UNBEKANNT] = 0.0
    p = softmax(punkte)
    ziel = max(p, key=p.get) if p else ORT_UNBEKANNT
    if ziel != ORT_UNBEKANNT and p[ziel] < ORT_MIN_WAHRSCHEINLICHKEIT:
        ziel = ORT_UNBEKANNT
    if not daten_ok:
        ziel = ORT_UNBEKANNT
    return OrtErgebnis(ziel, p, beitraege, daten_ok)


@dataclass
class OrtZustand:
    """Die angezeigte Antwort mit Hysterese und Mindestdauer."""

    antwort: str
    seit: datetime
    kandidat: str | None = None
    kandidat_seit: datetime | None = None
    letzte: OrtErgebnis | None = field(default=None, repr=False)

    def _soll_wechseln(self, e: OrtErgebnis) -> bool:
        if e.ziel == self.antwort:
            return False
        if e.ziel in (ORT_WEG, ORT_UNBEKANNT) or self.antwort in (ORT_WEG, ORT_UNBEKANNT):
            return True
        neu = e.wahrscheinlichkeiten.get(e.ziel, 0.0)
        alt = e.wahrscheinlichkeiten.get(self.antwort, 0.0)
        return neu - alt >= ORT_WECHSEL_ABSTAND

    def aktualisiere(self, e: OrtErgebnis, jetzt: datetime, mindestdauer_s: float) -> bool:
        """Gibt True zurück, wenn sich die Antwort ändert."""
        self.letzte = e
        if not self._soll_wechseln(e):
            self.kandidat = self.kandidat_seit = None
            return False
        if self.kandidat != e.ziel:
            self.kandidat, self.kandidat_seit = e.ziel, jetzt
        assert self.kandidat_seit is not None
        if (jetzt - self.kandidat_seit).total_seconds() >= mindestdauer_s:
            self.antwort, self.seit = e.ziel, jetzt
            self.kandidat = self.kandidat_seit = None
            return True
        return False

    def faellig_in(self, jetzt: datetime, mindestdauer_s: float) -> float | None:
        if self.kandidat is None or self.kandidat_seit is None:
            return None
        return max(mindestdauer_s - (jetzt - self.kandidat_seit).total_seconds(), 0.0)
