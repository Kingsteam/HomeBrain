"""Das Regelwerk: Fragen und Hinweis-Regeln als Daten.

Reine Python-Datenklassen ohne Home Assistant, damit sie sich einfach testen
lassen. Siehe docs/KONZEPT.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

from .const import (
    BEDINGUNGEN,
    MAX_FRAGEN,
    MAX_HINWEISE,
    MINDESTDAUER_MAX_S,
    PUNKTE_MAX,
    PUNKTE_MIN,
    SEIT_MINDESTENS_MAX_S,
)

_ID = re.compile(r"^[a-z0-9][a-z0-9_]{0,48}[a-z0-9]$")
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")


@dataclass
class Frage:
    """Eine Aussage, die HomeBrain mit Ja/Nein beantwortet."""

    id: str
    name: str
    beschreibung: str = ""
    bereich: str | None = None  # area_id von Home Assistant, None = ganzes Haus
    startwert: float = 0.0  # Punkte, bevor ein Hinweis zählt (0 = 50:50)
    kippen_ja: float = 60.0  # ab dieser Wahrscheinlichkeit (%) springt Nein auf Ja
    kippen_nein: float = 40.0  # unter dieser Wahrscheinlichkeit springt Ja auf Nein
    mindestdauer_s: float = 0.0  # so lange muss eine neue Antwort anliegen
    vorgabe_ohne_daten: bool = False  # Antwort, wenn zu wenige Hinweise bekannt sind
    mindest_hinweise: int = 1  # ab so vielen bekannten Hinweisen gilt daten_ok
    aktiv: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Frage:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            beschreibung=str(data.get("beschreibung", "")),
            bereich=data.get("bereich") or None,
            startwert=float(data.get("startwert", 0.0)),
            kippen_ja=float(data.get("kippen_ja", 60.0)),
            kippen_nein=float(data.get("kippen_nein", 40.0)),
            mindestdauer_s=float(data.get("mindestdauer_s", 0.0)),
            vorgabe_ohne_daten=bool(data.get("vorgabe_ohne_daten", False)),
            mindest_hinweise=int(data.get("mindest_hinweise", 1)),
            aktiv=bool(data.get("aktiv", True)),
        )


@dataclass
class Bedingung:
    """Wann ein Hinweis zutrifft (feste Bausteine)."""

    art: str  # zustand_ist | zustand_nicht | zahl_ueber | zahl_unter
    wert: Any
    seit_mindestens_s: float = 0.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bedingung:
        return cls(
            art=str(data["art"]),
            wert=data.get("wert"),
            seit_mindestens_s=float(data.get("seit_mindestens_s", 0.0)),
        )


@dataclass
class Hinweis:
    """Eine Beobachtung, die Punkte für eine Frage gibt."""

    id: str
    frage: str
    name: str
    quelle: str  # entity_id
    bedingung: Bedingung
    punkte: float
    aktiv: bool = True
    lernbar: bool = False
    herkunft: str = "von Hand"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Hinweis:
        return cls(
            id=str(data["id"]),
            frage=str(data["frage"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=Bedingung.from_dict(data["bedingung"]),
            punkte=float(data["punkte"]),
            aktiv=bool(data.get("aktiv", True)),
            lernbar=bool(data.get("lernbar", False)),
            herkunft=str(data.get("herkunft", "von Hand")),
        )


@dataclass
class Regelwerk:
    """Alle Fragen und Hinweise, mit Versionsnummer."""

    version: int = 0
    fragen: list[Frage] = field(default_factory=list)
    hinweise: list[Hinweis] = field(default_factory=list)
    geaendert_von: str = ""
    grund: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Regelwerk:
        return cls(
            version=int(data.get("version", 0)),
            fragen=[Frage.from_dict(f) for f in data.get("fragen", [])],
            hinweise=[Hinweis.from_dict(h) for h in data.get("hinweise", [])],
            geaendert_von=str(data.get("geaendert_von", "")),
            grund=str(data.get("grund", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def frage(self, frage_id: str) -> Frage | None:
        return next((f for f in self.fragen if f.id == frage_id), None)

    def hinweise_fuer(self, frage_id: str) -> list[Hinweis]:
        return [h for h in self.hinweise if h.frage == frage_id and h.aktiv]

    def validate(self) -> list[str]:
        """Prüft das Regelwerk. Leere Liste = in Ordnung."""
        fehler: list[str] = []
        if len(self.fragen) > MAX_FRAGEN:
            fehler.append(f"Zu viele Fragen ({len(self.fragen)} > {MAX_FRAGEN})")
        if len(self.hinweise) > MAX_HINWEISE:
            fehler.append(f"Zu viele Hinweise ({len(self.hinweise)} > {MAX_HINWEISE})")
        ids: set[str] = set()
        for f in self.fragen:
            if not _ID.match(f.id):
                fehler.append(f"Frage {f.id!r}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if f.id in ids:
                fehler.append(f"Frage {f.id!r}: Kennung doppelt")
            ids.add(f.id)
            if not 0 < f.kippen_nein <= f.kippen_ja < 100:
                fehler.append(f"Frage {f.id!r}: Grenzen müssen 0 < kippen_nein <= kippen_ja < 100 sein")
            if not 0 <= f.mindestdauer_s <= MINDESTDAUER_MAX_S:
                fehler.append(f"Frage {f.id!r}: mindestdauer_s außerhalb 0-{MINDESTDAUER_MAX_S}")
            if f.mindest_hinweise < 0:
                fehler.append(f"Frage {f.id!r}: mindest_hinweise darf nicht negativ sein")
            if not PUNKTE_MIN <= f.startwert <= PUNKTE_MAX:
                fehler.append(f"Frage {f.id!r}: startwert außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}")
        hids: set[str] = set()
        for h in self.hinweise:
            if not _ID.match(h.id):
                fehler.append(f"Hinweis {h.id!r}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if h.id in hids:
                fehler.append(f"Hinweis {h.id!r}: Kennung doppelt")
            hids.add(h.id)
            if h.frage not in ids:
                fehler.append(f"Hinweis {h.id!r}: Frage {h.frage!r} gibt es nicht")
            if not _ENTITY.match(h.quelle):
                fehler.append(f"Hinweis {h.id!r}: Quelle {h.quelle!r} ist keine Entität")
            if h.bedingung.art not in BEDINGUNGEN:
                fehler.append(f"Hinweis {h.id!r}: Bedingung {h.bedingung.art!r} unbekannt")
            elif h.bedingung.art in ("zahl_ueber", "zahl_unter"):
                try:
                    float(h.bedingung.wert)
                except (TypeError, ValueError):
                    fehler.append(f"Hinweis {h.id!r}: Wert muss eine Zahl sein")
            if not 0 <= h.bedingung.seit_mindestens_s <= SEIT_MINDESTENS_MAX_S:
                fehler.append(f"Hinweis {h.id!r}: seit_mindestens_s außerhalb 0-{SEIT_MINDESTENS_MAX_S}")
            if not PUNKTE_MIN <= h.punkte <= PUNKTE_MAX:
                fehler.append(f"Hinweis {h.id!r}: punkte außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}")
        return fehler
