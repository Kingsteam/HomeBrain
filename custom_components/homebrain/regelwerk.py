"""Das Regelwerk: Fragen und Hinweis-Regeln als Daten.

Reine Python-Datenklassen ohne Home Assistant, damit sie sich einfach testen
lassen. Siehe docs/KONZEPT.md.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import re
from typing import Any

from .const import (
    ATTR_PERSONEN,
    BEDINGUNGEN,
    MAX_FRAGEN,
    MAX_HINWEISE,
    MAX_ORTSFRAGEN,
    MAX_RAEUME,
    MINDESTDAUER_MAX_S,
    ORT_ARTEN,
    ORT_GEWICHTE,
    ORT_GEWICHTE_GRENZEN,
    ORT_UNBEKANNT,
    ORT_WEG,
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
    # Statt des Zustands ein Attribut der Quelle prüfen (z. B. „personen“).
    attribut: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bedingung:
        return cls(
            art=str(data["art"]),
            wert=data.get("wert"),
            seit_mindestens_s=float(data.get("seit_mindestens_s", 0.0)),
            attribut=str(data["attribut"]) if data.get("attribut") else None,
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
class Raum:
    """Ein Raum für Ortsfragen: wo er belegt gemeldet wird und wer Nachbar ist."""

    id: str  # area_id von Home Assistant
    name: str
    belegt: str  # entity_id; Zustand „belegt_wert“ = belegt
    nachbarn: list[str] = field(default_factory=list)
    belegt_wert: str = "on"
    # Attribut der Belegt-Quelle mit der Zahl der Figuren im Raum („“ = keins)
    personen_attribut: str = ATTR_PERSONEN

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Raum:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            belegt=str(data["belegt"]),
            nachbarn=[str(n) for n in data.get("nachbarn", [])],
            belegt_wert=str(data.get("belegt_wert", "on")),
            personen_attribut=str(data.get("personen_attribut", ATTR_PERSONEN)),
        )


@dataclass
class Bedingt:
    """Eine Quelle mit Bedingung, z. B. „Telefon nicht daheim seit 2 Minuten“."""

    name: str
    quelle: str
    bedingung: Bedingung
    # Nur bei „weg“: None = trifft zu → sicher weg (hart); Zahl = Punkte für „weg“
    # (negativ = spricht für daheim), gewogen gegen die Räume.
    punkte: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bedingt:
        punkte = data.get("punkte")
        return cls(
            name=str(data.get("name") or data["quelle"]),
            quelle=str(data["quelle"]),
            bedingung=Bedingung.from_dict(data["bedingung"]),
            punkte=None if punkte is None else float(punkte),
        )


@dataclass
class Gewichte:
    """Grundgewichte einer Ortsfrage. Fehlt ein Wert, gilt die Vorgabe aus const.py."""

    belegt: float = ORT_GEWICHTE["belegt"]  # Raum belegt
    frei: float = ORT_GEWICHTE["frei"]  # Raum sicher frei
    gedaechtnis: float = ORT_GEWICHTE["gedaechtnis"]  # zuletzt hier (verblasst)
    meldung: float = ORT_GEWICHTE["meldung"]  # Rückmeldung „ist hier“ (verblasst)
    raumwechsel: float = ORT_GEWICHTE["raumwechsel"]  # gemeldeter Wechsel A → B
    nachbar: float = ORT_GEWICHTE["nachbar"]  # Nachbarraum des letzten Raums
    ausschluss: float = ORT_GEWICHTE["ausschluss"]  # dort ist schon jemand anderes
    ausschluss_ab: float = ORT_GEWICHTE["ausschluss_ab"]  # ab dieser Sicherheit des anderen
    weg_grundwert: float = ORT_GEWICHTE["weg_grundwert"]  # Punkte für „weg“ ohne Hinweis
    min_wahrscheinlichkeit: float = ORT_GEWICHTE["min_wahrscheinlichkeit"]  # darunter „unbekannt“
    wechsel_abstand: float = ORT_GEWICHTE["wechsel_abstand"]  # so weit muss Neues vorne liegen

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Gewichte:
        data = data or {}
        return cls(**{k: float(data[k]) for k in ORT_GEWICHTE if k in data})


@dataclass
class Ortsfrage:
    """„In welchem Raum ist …?“ Antwort: Raum, „weg“ oder „unbekannt“."""

    id: str
    name: str
    art: str = "person"  # person | tier
    beschreibung: str = ""
    # Hinweise auf „weg“: ohne Punkte hart (trifft zu → weg), mit Punkten gewogen.
    weg: list[Bedingt] = field(default_factory=list)
    # Frühere Ortsfragen: deren Raum gibt hier Minuspunkte (dort ist schon jemand).
    ausschluss: list[str] = field(default_factory=list)
    # Trifft eine zu, gilt kein Ausschluss (z. B. Besuch da).
    ausschluss_ausser: list[Bedingt] = field(default_factory=list)
    halbwertszeit_s: float = 1800.0  # so schnell verblasst „zuletzt hier“
    mindestdauer_s: float = 5.0
    aktiv: bool = True
    gewichte: Gewichte = field(default_factory=Gewichte)

    @property
    def weg_hart(self) -> list[Bedingt]:
        return [b for b in self.weg if b.punkte is None]

    @property
    def weg_gewogen(self) -> list[Bedingt]:
        return [b for b in self.weg if b.punkte is not None]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Ortsfrage:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            art=str(data.get("art", "person")),
            beschreibung=str(data.get("beschreibung", "")),
            weg=[Bedingt.from_dict(b) for b in data.get("weg", [])],
            ausschluss=[str(a) for a in data.get("ausschluss", [])],
            ausschluss_ausser=[Bedingt.from_dict(b) for b in data.get("ausschluss_ausser", [])],
            halbwertszeit_s=float(data.get("halbwertszeit_s", 1800.0)),
            mindestdauer_s=float(data.get("mindestdauer_s", 5.0)),
            aktiv=bool(data.get("aktiv", True)),
            gewichte=Gewichte.from_dict(data.get("gewichte")),
        )


@dataclass
class OrtHinweis:
    """Eine Beobachtung, die Punkte für „Wesen ist in diesem Raum“ gibt."""

    id: str
    ortsfrage: str
    raum: str
    name: str
    quelle: str
    bedingung: Bedingung
    punkte: float
    aktiv: bool = True
    herkunft: str = "von Hand"
    # Zusatzbedingungen: der Hinweis zählt nur, wenn alle zutreffen (z. B. „Person A im Bett“)
    auch: list[Bedingt] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OrtHinweis:
        return cls(
            id=str(data["id"]),
            ortsfrage=str(data["ortsfrage"]),
            raum=str(data["raum"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=Bedingung.from_dict(data["bedingung"]),
            punkte=float(data["punkte"]),
            aktiv=bool(data.get("aktiv", True)),
            herkunft=str(data.get("herkunft", "von Hand")),
            auch=[Bedingt.from_dict(b) for b in data.get("auch", [])],
        )


@dataclass
class Regelwerk:
    """Alle Fragen und Hinweise, mit Versionsnummer."""

    version: int = 0
    fragen: list[Frage] = field(default_factory=list)
    hinweise: list[Hinweis] = field(default_factory=list)
    raeume: list[Raum] = field(default_factory=list)
    ortsfragen: list[Ortsfrage] = field(default_factory=list)
    orthinweise: list[OrtHinweis] = field(default_factory=list)
    # Ereignis-Entitäten mit Attributen von_id/nach_id: „jemand ging von A nach B“
    raumwechsel: list[str] = field(default_factory=list)
    geaendert_von: str = ""
    grund: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Regelwerk:
        return cls(
            version=int(data.get("version", 0)),
            fragen=[Frage.from_dict(f) for f in data.get("fragen", [])],
            hinweise=[Hinweis.from_dict(h) for h in data.get("hinweise", [])],
            raeume=[Raum.from_dict(r) for r in data.get("raeume", [])],
            ortsfragen=[Ortsfrage.from_dict(o) for o in data.get("ortsfragen", [])],
            orthinweise=[OrtHinweis.from_dict(h) for h in data.get("orthinweise", [])],
            raumwechsel=[str(r) for r in data.get("raumwechsel", [])],
            geaendert_von=str(data.get("geaendert_von", "")),
            grund=str(data.get("grund", "")),
        )

    def ortsfrage(self, ortsfrage_id: str) -> Ortsfrage | None:
        return next((o for o in self.ortsfragen if o.id == ortsfrage_id), None)

    def orthinweise_fuer(self, ortsfrage_id: str) -> list[OrtHinweis]:
        return [h for h in self.orthinweise if h.ortsfrage == ortsfrage_id and h.aktiv]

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
        fehler.extend(self._validate_orte(ids, hids))
        return fehler

    def _validate_orte(self, frage_ids: set[str], hinweis_ids: set[str]) -> list[str]:
        fehler: list[str] = []
        if len(self.raeume) > MAX_RAEUME:
            fehler.append(f"Zu viele Räume ({len(self.raeume)} > {MAX_RAEUME})")
        if len(self.ortsfragen) > MAX_ORTSFRAGEN:
            fehler.append(f"Zu viele Ortsfragen ({len(self.ortsfragen)} > {MAX_ORTSFRAGEN})")
        rids: set[str] = set()
        for r in self.raeume:
            if not _ID.match(r.id) or r.id in (ORT_WEG, ORT_UNBEKANNT):
                fehler.append(f"Raum {r.id!r}: Kennung nur a-z, 0-9, _ (2-50 Zeichen), nicht weg/unbekannt")
            if r.id in rids:
                fehler.append(f"Raum {r.id!r}: Kennung doppelt")
            rids.add(r.id)
            if not _ENTITY.match(r.belegt):
                fehler.append(f"Raum {r.id!r}: belegt {r.belegt!r} ist keine Entität")
            if not r.belegt_wert:
                fehler.append(f"Raum {r.id!r}: belegt_wert darf nicht leer sein")
        for r in self.raeume:
            for n in r.nachbarn:
                if n not in rids:
                    fehler.append(f"Raum {r.id!r}: Nachbar {n!r} gibt es nicht")
        oids: list[str] = []
        for o in self.ortsfragen:
            if not _ID.match(o.id):
                fehler.append(f"Ortsfrage {o.id!r}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if o.id in oids or o.id in frage_ids:
                fehler.append(f"Ortsfrage {o.id!r}: Kennung doppelt")
            if o.art not in ORT_ARTEN:
                fehler.append(f"Ortsfrage {o.id!r}: art muss person oder tier sein")
            for a in o.ausschluss:
                if a not in oids:
                    fehler.append(f"Ortsfrage {o.id!r}: Ausschluss {a!r} muss eine frühere Ortsfrage sein")
            if not 60 <= o.halbwertszeit_s <= SEIT_MINDESTENS_MAX_S:
                fehler.append(f"Ortsfrage {o.id!r}: halbwertszeit_s außerhalb 60-{SEIT_MINDESTENS_MAX_S}")
            if not 0 <= o.mindestdauer_s <= MINDESTDAUER_MAX_S:
                fehler.append(f"Ortsfrage {o.id!r}: mindestdauer_s außerhalb 0-{MINDESTDAUER_MAX_S}")
            for b in [*o.weg, *o.ausschluss_ausser]:
                fehler.extend(_pruefe_bedingt(f"Ortsfrage {o.id!r}", b))
            for b in o.weg_gewogen:
                if not PUNKTE_MIN <= b.punkte <= PUNKTE_MAX:  # type: ignore[operator]
                    fehler.append(
                        f"Ortsfrage {o.id!r}: weg {b.name!r} punkte außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}"
                    )
            for b in o.ausschluss_ausser:
                if b.punkte is not None:
                    fehler.append(f"Ortsfrage {o.id!r}: ausschluss_ausser hat keine Punkte")
            for k, (lo, hi) in ORT_GEWICHTE_GRENZEN.items():
                if not lo <= getattr(o.gewichte, k) <= hi:
                    fehler.append(f"Ortsfrage {o.id!r}: gewichte.{k} außerhalb {lo}-{hi}")
            oids.append(o.id)
        if self.ortsfragen and not self.raeume:
            fehler.append("Ortsfragen brauchen mindestens einen Raum")
        ohids: set[str] = set(hinweis_ids)
        for h in self.orthinweise:
            if not _ID.match(h.id):
                fehler.append(f"Ort-Hinweis {h.id!r}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if h.id in ohids:
                fehler.append(f"Ort-Hinweis {h.id!r}: Kennung doppelt")
            ohids.add(h.id)
            if h.ortsfrage not in oids:
                fehler.append(f"Ort-Hinweis {h.id!r}: Ortsfrage {h.ortsfrage!r} gibt es nicht")
            if h.raum not in rids:
                fehler.append(f"Ort-Hinweis {h.id!r}: Raum {h.raum!r} gibt es nicht")
            fehler.extend(_pruefe_bedingt(f"Ort-Hinweis {h.id!r}", Bedingt(h.name, h.quelle, h.bedingung)))
            for b in h.auch:
                fehler.extend(_pruefe_bedingt(f"Ort-Hinweis {h.id!r} (auch)", b))
            if not PUNKTE_MIN <= h.punkte <= PUNKTE_MAX:
                fehler.append(f"Ort-Hinweis {h.id!r}: punkte außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}")
        for q in self.raumwechsel:
            if not _ENTITY.match(q):
                fehler.append(f"Raumwechsel-Quelle {q!r} ist keine Entität")
        if len(self.hinweise) + len(self.orthinweise) > MAX_HINWEISE:
            fehler.append(f"Zu viele Hinweise zusammen (> {MAX_HINWEISE})")
        return fehler

    def quellen(self) -> set[str]:
        """Alle Entitäten, die das Regelwerk liest."""
        q = {h.quelle for h in self.hinweise if h.aktiv}
        q |= {r.belegt for r in self.raeume}
        q |= {h.quelle for h in self.orthinweise if h.aktiv}
        q |= {b.quelle for h in self.orthinweise if h.aktiv for b in h.auch}
        q |= set(self.raumwechsel)
        for o in self.ortsfragen:
            q |= {b.quelle for b in [*o.weg, *o.ausschluss_ausser]}
        return q


def _pruefe_bedingt(wo: str, b: Bedingt) -> list[str]:
    fehler: list[str] = []
    if not _ENTITY.match(b.quelle):
        fehler.append(f"{wo}: Quelle {b.quelle!r} ist keine Entität")
    if b.bedingung.art not in BEDINGUNGEN:
        fehler.append(f"{wo}: Bedingung {b.bedingung.art!r} unbekannt")
    elif b.bedingung.art in ("zahl_ueber", "zahl_unter"):
        try:
            float(b.bedingung.wert)
        except (TypeError, ValueError):
            fehler.append(f"{wo}: Wert muss eine Zahl sein")
    if not 0 <= b.bedingung.seit_mindestens_s <= SEIT_MINDESTENS_MAX_S:
        fehler.append(f"{wo}: seit_mindestens_s außerhalb 0-{SEIT_MINDESTENS_MAX_S}")
    return fehler
