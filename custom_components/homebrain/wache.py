"""Auffälligkeiten im Netz erkennen: unklar, widersprüchlich, flatternd, Quelle ausgefallen.

Ohne Home Assistant. Die Wache bekommt regelmäßig den Stand (Antworten, Gesundheit
der Quellen, Treffer an Prüfpunkten) und führt je Auffälligkeit eine Episode: Sie
beginnt, wenn die Bedingung erstmals gilt, wird nach einer Wartezeit „fällig“
(dann wird gemeldet oder einmal nachgefragt) und endet, wenn die Bedingung endet.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .const import ORT_UNBEKANNT

EINSTELLUNGEN: dict[str, Any] = {
    "melden": True,  # massive Auffälligkeiten als Mitteilung in Home Assistant
    "nachfragen_unklar": False,  # bei „unbekannt“ oder schwachem Ergebnis einmal nachfragen
    "nachfragen_widerspruch": False,  # bei langem Widerspruch nachfragen
    "notify": "",  # Dienst für die Nachfrage, z. B. „notify.mobile_app_…“
    "unklar_nach_min": 30,
    "widerspruch_nach_min": 60,
    "schwach_unter": 60,  # Sicherheit in Prozent, darunter gilt das Ergebnis als schwach
    "ruhe_von": "22:00",
    "ruhe_bis": "07:00",
    "hoechstens_pro_tag": 5,
    "knoten": [],  # nur bei diesen Knoten nachfragen (leer = bei allen)
}
GRENZEN: dict[str, tuple[float, float]] = {
    "unklar_nach_min": (1, 1440),
    "widerspruch_nach_min": (1, 1440),
    "schwach_unter": (0, 95),
    "hoechstens_pro_tag": (0, 50),
}
WIDERSPRUCH_PUNKTE = 2.0  # so viele Punkte müssen dafür UND dagegen sprechen
FLATTERN_WECHSEL = 6  # so viele Wechsel in einer Stunde gelten als Flattern
QUELLE_AUS_MIN = 30
TREFFER_MIN_PUNKTE = 8
TREFFER_SCHLECHT = 0.6


def pruefe_einstellungen(neu: dict[str, Any]) -> dict[str, Any]:
    """Nur bekannte Felder, mit passendem Typ und in ihren Grenzen. Wirft ValueError."""
    aus: dict[str, Any] = {}
    for feld, wert in neu.items():
        if feld not in EINSTELLUNGEN:
            raise ValueError(f"Unbekannte Einstellung {feld!r}")
        vorgabe = EINSTELLUNGEN[feld]
        if isinstance(vorgabe, bool):
            aus[feld] = bool(wert)
        elif isinstance(vorgabe, list):
            aus[feld] = [str(x) for x in wert]
        elif feld in GRENZEN:
            lo, hi = GRENZEN[feld]
            zahl = float(wert)
            if not lo <= zahl <= hi:
                raise ValueError(f"{feld} außerhalb {lo:g}-{hi:g}")
            aus[feld] = int(zahl)
        elif feld.startswith("ruhe_"):
            text = str(wert)
            if text and not (len(text) == 5 and text[2] == ":" and text[:2].isdigit() and text[3:].isdigit()):
                raise ValueError(f"{feld}: Uhrzeit als HH:MM")
            aus[feld] = text
        else:
            aus[feld] = str(wert)
    return aus


def in_ruhezeit(e: dict[str, Any], lokal: datetime) -> bool:
    von, bis = e.get("ruhe_von") or "", e.get("ruhe_bis") or ""
    if not von or not bis or von == bis:
        return False
    t = f"{lokal.hour:02d}:{lokal.minute:02d}"
    return von <= t < bis if von < bis else (t >= von or t < bis)


@dataclass
class Episode:
    """Eine Auffälligkeit, solange sie anhält."""

    art: str  # unklar | schwach | widerspruch | flattern | quelle_aus | trifft_selten
    knoten: str  # Knoten oder Quelle
    name: str
    seit: datetime
    text: str = ""
    faellig: bool = False  # Wartezeit vorbei: steht in der Liste
    massiv: bool = False
    nachgefragt: bool = False
    gemeldet: bool = False
    auswahl: list[dict[str, str]] = field(default_factory=list)  # mögliche Antworten für die Nachfrage

    @property
    def id(self) -> str:
        return f"{self.art}:{self.knoten}"

    def als_dict(self, jetzt: datetime) -> dict[str, Any]:
        return {
            "id": self.id,
            "art": self.art,
            "knoten": self.knoten,
            "name": self.name,
            "seit": self.seit.isoformat(),
            "dauer_min": int((jetzt - self.seit).total_seconds() // 60),
            "text": self.text,
            "massiv": self.massiv,
            "nachgefragt": self.nachgefragt,
        }


class Wache:
    """Führt die Episoden und sagt, was neu zu melden oder zu fragen ist."""

    def __init__(self) -> None:
        self.episoden: dict[str, Episode] = {}
        self._antwort: dict[str, Any] = {}
        self._wechsel: dict[str, deque[datetime]] = {}
        self._fragen_heute: deque[datetime] = deque(maxlen=200)

    def liste(self, jetzt: datetime) -> list[dict[str, Any]]:
        faellig = [e for e in self.episoden.values() if e.faellig]
        return [e.als_dict(jetzt) for e in sorted(faellig, key=lambda e: (not e.massiv, e.seit))]

    def pruefe(
        self,
        jetzt: datetime,
        einstellungen: dict[str, Any],
        antworten: dict[str, dict[str, Any]],
        gesundheit: list[dict[str, Any]],
        treffer: dict[str, dict[str, int]],
    ) -> tuple[list[Episode], list[Episode]]:
        """Stand einrechnen. Gibt (neu fällige, gerade beendete) Episoden zurück."""
        e = EINSTELLUNGEN | einstellungen
        gefunden: dict[str, tuple[Episode, float, bool]] = {}

        def merke(art: str, knoten: str, name: str, text: str, nach_min: float, massiv: bool, auswahl=None):
            ep = Episode(art, knoten, name, jetzt, text, auswahl=auswahl or [])
            gefunden[ep.id] = (ep, nach_min, massiv)

        for kennung, a in antworten.items():
            name = str(a.get("name") or kennung)
            self._zaehle_wechsel(kennung, a.get("antwort"), jetzt)
            ist_frage = "wahrscheinlichkeit" in a
            sicher = float(a.get("sicherheit", 100))
            if (ist_frage and a.get("daten_ok") is False) or a.get("antwort") == ORT_UNBEKANNT:
                text = "Keine brauchbaren Daten" if ist_frage else "Kein Wert liegt deutlich vorn"
                merke("unklar", kennung, name, text, e["unklar_nach_min"], False, _auswahl(a, ist_frage))
            elif sicher < e["schwach_unter"]:
                text = f"Nur {sicher:.0f} % sicher"
                merke("schwach", kennung, name, text, e["unklar_nach_min"], False, _auswahl(a, ist_frage))
            if ist_frage:
                punkte = [float(h.get("punkte") or 0) for h in a.get("hinweise") or []]
                dafuer, dagegen = sum(p for p in punkte if p > 0), -sum(p for p in punkte if p < 0)
                if dafuer >= WIDERSPRUCH_PUNKTE and dagegen >= WIDERSPRUCH_PUNKTE:
                    text = f"{dafuer:.1f} Punkte dafür und {dagegen:.1f} dagegen"
                    stark = min(dafuer, dagegen) >= 2 * WIDERSPRUCH_PUNKTE
                    merke(
                        "widerspruch",
                        kennung,
                        name,
                        text,
                        e["widerspruch_nach_min"],
                        stark,
                        _auswahl(a, True),
                    )
            wechsel = self._wechsel.get(kennung, ())
            if len(wechsel) >= FLATTERN_WECHSEL:
                merke("flattern", kennung, name, f"{len(wechsel)} Wechsel in einer Stunde", 0, True)
            t = treffer.get(kennung) or {}
            if (
                t.get("anzahl", 0) >= TREFFER_MIN_PUNKTE
                and t.get("treffer", 0) / t["anzahl"] < TREFFER_SCHLECHT
            ):
                text = f"Nur {t['treffer']} von {t['anzahl']} sicheren Momenten richtig"
                merke("trifft_selten", kennung, name, text, 0, True)
        # Ein ausgefallener Sensor ist nur dann ein Problem, wenn das Netz ihn nicht ersetzen kann: Dafür ist
        # es da. Laut gemeldet wird er erst, wenn gerade eine Antwort ohne Daten dasteht; sonst steht er nur
        # leise in der Liste.
        ohne_daten = any(
            a.get("daten_ok") is False or a.get("antwort") == ORT_UNBEKANNT for a in antworten.values()
        )
        for q in gesundheit:
            if q.get("verfuegbar") is False:
                merke(
                    "quelle_aus",
                    str(q["quelle"]),
                    str(q["quelle"]),
                    "Quelle nicht verfügbar, eine Antwort hat dadurch zu wenige Daten"
                    if ohne_daten
                    else "Quelle nicht verfügbar; andere Sensoren springen ein",
                    QUELLE_AUS_MIN,
                    ohne_daten,
                )

        beendet = [ep for kennung, ep in self.episoden.items() if kennung not in gefunden]
        for ep in beendet:
            del self.episoden[ep.id]
        neu: list[Episode] = []
        for kennung, (frisch, nach_min, massiv) in gefunden.items():
            ep = self.episoden.setdefault(kennung, frisch)
            ep.text, ep.auswahl, ep.name = frisch.text, frisch.auswahl, frisch.name
            ep.massiv = ep.massiv or massiv
            if not ep.faellig and jetzt - ep.seit >= timedelta(minutes=nach_min):
                ep.faellig = True
                neu.append(ep)
        return neu, [ep for ep in beendet if ep.faellig]

    def darf_fragen(
        self, ep: Episode, einstellungen: dict[str, Any], jetzt: datetime, lokal: datetime
    ) -> bool:
        """Einmal je Episode, nur wenn eingeschaltet, nicht in der Ruhezeit, nicht zu oft am Tag."""
        e = EINSTELLUNGEN | einstellungen
        erlaubt = (ep.art in ("unklar", "schwach") and e["nachfragen_unklar"]) or (
            ep.art == "widerspruch" and e["nachfragen_widerspruch"]
        )
        if not erlaubt or ep.nachgefragt or not ep.auswahl or not e["notify"]:
            return False
        if e["knoten"] and ep.knoten not in e["knoten"]:
            return False
        if in_ruhezeit(e, lokal):
            return False
        while self._fragen_heute and jetzt - self._fragen_heute[0] > timedelta(hours=24):
            self._fragen_heute.popleft()
        return len(self._fragen_heute) < e["hoechstens_pro_tag"]

    def gefragt(self, ep: Episode, jetzt: datetime) -> None:
        ep.nachgefragt = True
        self._fragen_heute.append(jetzt)

    def _zaehle_wechsel(self, kennung: str, antwort: Any, jetzt: datetime) -> None:
        wechsel = self._wechsel.setdefault(kennung, deque(maxlen=100))
        if kennung in self._antwort and self._antwort[kennung] != antwort:
            wechsel.append(jetzt)
        self._antwort[kennung] = antwort
        while wechsel and jetzt - wechsel[0] > timedelta(hours=1):
            wechsel.popleft()


def _auswahl(a: dict[str, Any], ist_frage: bool) -> list[dict[str, str]]:
    """Mögliche Antworten für die Nachfrage: Ja/Nein oder die drei wahrscheinlichsten Werte."""
    if ist_frage:
        return [{"wert": "on", "titel": "Ja"}, {"wert": "off", "titel": "Nein"}]
    return [
        {"wert": str(k["raum"]), "titel": str(k.get("name") or k["raum"])}
        for k in (a.get("kandidaten") or [])[:3]
        if k.get("raum") != ORT_UNBEKANNT
    ]
