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
    # nur Folgen (Muster):
    stufe: int = 0  # so viele Schritte sind schon erfüllt
    stufe_zeit: datetime | None = None
    erkannt: datetime | None = None
    neu_noetig: bool = False  # nach einem Treffer muss Schritt 1 erst wieder enden

    def rechne(
        self,
        teile: list[bool | None],
        jetzt: datetime,
        ohne: list[bool | None] | None = None,
        lokal: datetime | None = None,
    ) -> float | None:
        """Neue Werte der Teile einrechnen. Gibt zurück, wann neu zu rechnen ist (Sekunden).

        `ohne`: Werte der Abbruch-Bedingungen einer Folge. `lokal`: Ortszeit für „uhrzeit“.
        """
        m = self.merkmal
        if m.art == "uhrzeit":
            return self._uhrzeit(lokal or jetzt)
        while len(self.spuren) < len(teile):
            self.spuren.append(Spur())
        for spur, wert in zip(self.spuren, teile, strict=False):
            spur.merke(wert, jetzt)
        if m.art == "mindestens":
            return self._mindestens(teile, jetzt)
        if m.art == "zaehler":
            return self._zaehler(jetzt)
        if m.art == "folge":
            return self._folge(teile, ohne or [], jetzt)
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

    def _folge(self, teile: list[bool | None], ohne: list[bool | None], jetzt: datetime) -> float | None:
        """Muster: die Schritte treten der Reihe nach ein."""
        m = self.merkmal
        if any(ohne):
            self.stufe = 0
        alt = self.stufe and m.innerhalb_s > 0 and self.stufe_zeit is not None
        if alt and (jetzt - self.stufe_zeit).total_seconds() > m.innerhalb_s:  # type: ignore[operator]
            self.stufe = 0  # zu lange nichts: von vorn
        if teile[0] is False:  # „weiß nicht“ (Neustart, Funkloch) ist kein Ende
            self.neu_noetig = False
        while self.stufe < len(teile):
            i, spur = self.stufe, self.spuren[self.stufe]
            if i == 0:
                erfuellt = bool(teile[0]) and not self.neu_noetig
            elif m.streng:  # muss nach dem vorigen Schritt neu wahr geworden sein
                erfuellt = bool(spur.anstiege) and spur.anstiege[-1] > self.stufe_zeit  # type: ignore[operator]
            else:  # darf schon wahr sein oder nach dem vorigen Schritt wahr gewesen sein
                war = spur.wahr_bis is not None and spur.wahr_bis > self.stufe_zeit  # type: ignore[operator]
                erfuellt = bool(teile[i]) or war
            if not erfuellt:
                break
            self.stufe += 1
            self.stufe_zeit = jetzt
        if self.stufe == len(teile):
            self.erkannt, self.stufe, self.neu_noetig = jetzt, 0, True
        dauer = m.nachwirkung_s or 60.0
        if self.erkannt is not None:
            rest = dauer - (jetzt - self.erkannt).total_seconds()
            if rest > 0:
                self.wert, self.grund = True, f"Ablauf erkannt vor {dauer - rest:.0f} s"
                return rest
        self.wert = None if all(t is None for t in teile) else False
        self.grund = f"Schritt {self.stufe} von {len(teile)}"
        if self.stufe and m.innerhalb_s > 0 and self.stufe_zeit is not None:
            return max(m.innerhalb_s - (jetzt - self.stufe_zeit).total_seconds(), 0.0) + 1.0
        return None

    def _uhrzeit(self, lokal: datetime) -> float | None:
        m = self.merkmal
        try:
            von = int(m.von[:2]) * 60 + int(m.von[3:5])
            bis = int(m.bis[:2]) * 60 + int(m.bis[3:5])
        except ValueError:
            self.wert, self.grund = None, "Uhrzeit ungültig"
            return None
        t = lokal.hour * 60 + lokal.minute + lokal.second / 60
        tag = lokal.weekday()
        if von <= bis:
            drin = von <= t < bis
        else:  # über Mitternacht: zählt zum Tag, an dem das Fenster begann
            drin = t >= von or t < bis
            if t < bis:
                tag = (tag - 1) % 7
        self.wert = drin and (not m.tage or tag in m.tage)
        self.grund = f"{m.von}–{m.bis}"
        bis_grenze = min(((g - t) % 1440) or 1440 for g in (von, bis))
        return bis_grenze * 60 + 1.0
