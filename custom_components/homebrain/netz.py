"""Merkmale im Schlussnetz: Zwischensignale mit Gedächtnis.

Ohne Home Assistant, damit es sich direkt testen lässt. Der Kern (core.py)
liefert die Werte der Quellen; hier wird entschieden, ob ein Merkmal zutrifft,
und wann es neu gerechnet werden muss (Nachwirkung, Zeitfenster laufen ab).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

from .const import MAX_ZAEHLER
from .regelwerk import Merkmal


@dataclass
class Spur:
    """Was eine einzelne Bedingung zuletzt war."""

    zuletzt: bool | None = None
    wahr_bis: datetime | None = None  # zuletzt wahr gesehen (jetzt, solange wahr)
    anstiege: deque[datetime] = field(default_factory=lambda: deque(maxlen=MAX_ZAEHLER))

    def merke(self, wert: bool | None, jetzt: datetime) -> None:
        if wert:
            # Als Ereignis zählt nur nein → ja. Nach „weiß nicht“ (Neustart, Funkloch)
            # ist unklar, ob es wirklich neu wahr wurde.
            if self.zuletzt is False:
                self.anstiege.append(jetzt)
            self.wahr_bis = jetzt
        elif self.zuletzt is True:
            self.wahr_bis = jetzt  # endet jetzt, auch wenn die Quelle nur verschwindet
        self.zuletzt = wert

    def rest(self, jetzt: datetime, fenster_s: float) -> float | None:
        """Sekunden, die eine vergangene Wahr-Phase noch nachwirkt (None = nicht mehr)."""
        if self.wahr_bis is None or fenster_s <= 0:
            return None
        r = fenster_s - (jetzt - self.wahr_bis).total_seconds()
        return r if r > 0 else None


@dataclass
class MerkmalStand:
    """Merkmal mit Gedächtnis und letztem Ergebnis."""

    merkmal: Merkmal
    wert: bool | None = None
    grund: str = ""
    spuren: list[Spur] = field(default_factory=list)

    def rechne(self, teile: list[bool | None], jetzt: datetime) -> float | None:
        """Neue Werte der Teile einrechnen. Gibt zurück, wann neu zu rechnen ist (Sekunden)."""
        m = self.merkmal
        while len(self.spuren) < len(teile):
            self.spuren.append(Spur())
        for spur, wert in zip(self.spuren, teile, strict=False):
            spur.merke(wert, jetzt)
        if m.art == "mindestens":
            return self._mindestens(teile, jetzt)
        if m.art == "zaehler":
            return self._zaehler(jetzt)
        return self._bedingung(teile[0], jetzt)

    def _bedingung(self, wert: bool | None, jetzt: datetime) -> float | None:
        if wert:
            self.wert, self.grund = True, "trifft zu"
            return None
        rest = self.spuren[0].rest(jetzt, self.merkmal.nachwirkung_s)
        if rest is not None:
            self.wert, self.grund = True, f"traf vor {self.merkmal.nachwirkung_s - rest:.0f} s zu"
            return rest
        self.wert = None if wert is None else False
        self.grund = "Quelle unbekannt" if wert is None else "trifft nicht zu"
        return None

    def _mindestens(self, teile: list[bool | None], jetzt: datetime) -> float | None:
        m = self.merkmal
        ja = unbekannt = 0
        naechste: float | None = None
        for spur, wert in zip(self.spuren, teile, strict=False):
            if wert:
                ja += 1
                continue
            rest = spur.rest(jetzt, m.innerhalb_s)
            if rest is not None:
                ja += 1
                naechste = rest if naechste is None else min(naechste, rest)
            elif wert is None:
                unbekannt += 1
        if ja >= m.anzahl:
            self.wert = True
        elif ja + unbekannt < m.anzahl:
            self.wert = False
        else:
            self.wert = None
        self.grund = f"{ja} von {len(teile)} (nötig {m.anzahl})"
        return naechste

    def _zaehler(self, jetzt: datetime) -> float | None:
        m = self.merkmal
        anstiege = self.spuren[0].anstiege
        while anstiege and (jetzt - anstiege[0]).total_seconds() > m.innerhalb_s:
            anstiege.popleft()
        self.wert = len(anstiege) >= m.anzahl
        self.grund = f"{len(anstiege)}× in {m.innerhalb_s:.0f} s (nötig {m.anzahl})"
        if not anstiege:
            return None
        return max(m.innerhalb_s - (jetzt - anstiege[0]).total_seconds(), 0.0)
