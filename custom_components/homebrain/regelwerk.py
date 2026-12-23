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
    MAX_ANKER,
    MAX_FRAGEN,
    MAX_GEWOHNHEITEN,
    MAX_HINWEISE,
    MAX_LOSLASSEN,
    MAX_MERKMALE,
    MAX_NUR_WENN,
    MAX_ORTSFRAGEN,
    MAX_RAEUME,
    MAX_URSACHEN,
    MAX_WERTE,
    MAX_ZUSTAENDE,
    MERKMAL_ARTEN,
    MINDESTDAUER_MAX_S,
    NACHWIRKUNG_MAX_S,
    ORT_ARTEN,
    ORT_GEWICHTE,
    ORT_GEWICHTE_GRENZEN,
    ORT_UNBEKANNT,
    ORT_WEG,
    PUNKTE_MAX,
    PUNKTE_MIN,
    SEIT_MINDESTENS_MAX_S,
    TAGTYPEN,
    VERFALL_MAX_S,
    VERWEIS_MERKMAL,
    VERWEIS_SCHLUSS,
)

_ID = re.compile(r"^[a-z0-9][a-z0-9_]{0,48}[a-z0-9]$")
_ENTITY = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_STANDARD_BEDINGUNG: dict[str, Any] = {"art": "zustand_ist", "wert": "on"}
_JA_NEIN = ("on", "off")
_UHR = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_EIGEN = "homebrain_"  # Präfix der eigenen Entitäten (Fragen, Ortsfragen)


def _paare(bedingte: Any) -> list[tuple[str, Any]]:
    return [(b.quelle, b.bedingung) for b in bedingte]


def _schliessen_aus(a: Any, b: Any) -> bool:
    """Können zwei Bedingungen auf dieselbe Quelle nie zugleich wahr sein?"""
    if a.attribut != b.attribut:
        return False
    arten = {a.art, b.art}
    if arten == {"zustand_ist"}:
        return str(a.wert) != str(b.wert)
    if arten == {"zustand_ist", "zustand_nicht"}:
        return str(a.wert) == str(b.wert)
    if arten == {"zahl_ueber", "zahl_unter"} and a.unschaerfe == b.unschaerfe == 0:
        ueber, unter = (a, b) if a.art == "zahl_ueber" else (b, a)
        try:
            return float(unter.wert) <= float(ueber.wert)
        except (TypeError, ValueError):
            return False
    return False


def _nie_zugleich(a: list[tuple[str, Any]], b: list[tuple[str, Any]]) -> bool:
    """Gibt es eine Quelle, deren Bedingungen in a und b sich ausschließen?"""
    return any(qa == qb and _schliessen_aus(ba, bb) for qa, ba in a for qb, bb in b)


def _kreis(abh: dict[Any, set[Any]], rest: list[Any]) -> list[Any]:
    """Einen Kreis unter den nicht rechenbaren Knoten finden: [a, b, …, a] (a hängt von b ab …)."""
    offen = set(rest)
    weg: list[Any] = []
    n = rest[0]
    while n not in weg:
        weg.append(n)
        n = next(iter(sorted(abh[n] & offen)), None)
        if n is None:  # hängt nur an anderem Kreis: kommt nicht vor, rest ist sonst leer
            return weg
    return [*weg[weg.index(n) :], n]


def verweis(quelle: str) -> tuple[str, str]:
    """Worauf eine Quelle zeigt: („entitaet“, entity_id), („merkmal“, id) oder („schluss“, id)."""
    domaene, _, rest = quelle.partition(".")
    if domaene in (VERWEIS_MERKMAL, VERWEIS_SCHLUSS):
        return domaene, rest
    return "entitaet", quelle


def _bedingung(data: dict[str, Any]) -> Bedingung:
    """Ohne Angabe gilt „ist an“ (praktisch für Verweise auf Merkmale und Schlüsse)."""
    return Bedingung.from_dict(data.get("bedingung") or _STANDARD_BEDINGUNG)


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
    mindestdauer_ja_s: float | None = None  # eigene Wartezeit für Nein → Ja (None = wie mindestdauer_s)
    vorgabe_ohne_daten: bool = False  # Antwort, wenn zu wenige Hinweise bekannt sind
    mindest_hinweise: int = 1  # ab so vielen bekannten Hinweisen gilt daten_ok
    aktiv: bool = True
    # Fehlerkosten: wie teuer ein falsches Ja bzw. ein falsches Nein ist (beliebige Einheit).
    # Sind beide gesetzt, ergibt sich daraus die Kipp-Schwelle (statt kippen_ja/kippen_nein).
    kosten_falsch_ja: float = 0.0
    kosten_falsch_nein: float = 0.0

    def wartezeit(self, ziel: bool) -> float:
        """So lange muss die neue Antwort `ziel` anliegen, bevor sie gilt."""
        if ziel and self.mindestdauer_ja_s is not None:
            return self.mindestdauer_ja_s
        return self.mindestdauer_s

    @property
    def grenze_ja(self) -> float:
        """Ab dieser Wahrscheinlichkeit (%) springt Nein auf Ja."""
        if self.kosten_falsch_ja > 0 and self.kosten_falsch_nein > 0:
            mitte = 100 * self.kosten_falsch_ja / (self.kosten_falsch_ja + self.kosten_falsch_nein)
            return min(max(mitte + 5, 2.0), 98.0)
        return self.kippen_ja

    @property
    def grenze_nein(self) -> float:
        """Unter dieser Wahrscheinlichkeit (%) springt Ja auf Nein."""
        if self.kosten_falsch_ja > 0 and self.kosten_falsch_nein > 0:
            return max(self.grenze_ja - 10, 1.0)
        return self.kippen_nein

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
            mindestdauer_ja_s=(
                None if data.get("mindestdauer_ja_s") is None else float(data["mindestdauer_ja_s"])
            ),
            vorgabe_ohne_daten=bool(data.get("vorgabe_ohne_daten", False)),
            mindest_hinweise=int(data.get("mindest_hinweise", 1)),
            aktiv=bool(data.get("aktiv", True)),
            kosten_falsch_ja=float(data.get("kosten_falsch_ja", 0.0)),
            kosten_falsch_nein=float(data.get("kosten_falsch_nein", 0.0)),
        )


@dataclass
class Bedingung:
    """Wann ein Hinweis zutrifft (feste Bausteine)."""

    art: str  # zustand_ist | zustand_nicht | zahl_ueber | zahl_unter
    wert: Any
    seit_mindestens_s: float = 0.0
    # Statt des Zustands ein Attribut der Quelle prüfen (z. B. „personen“).
    attribut: str | None = None
    # Hat die Quelle so lange nichts gemeldet, zählt sie als „weiß nicht“ (0 = nie)
    veraltet_nach_s: float = 0.0
    # Unscharfer Zahlen-Vergleich: so weit um den Grenzwert geht „nein“ weich in „ja“ über (0 = hart)
    unschaerfe: float = 0.0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Bedingung:
        return cls(
            art=str(data["art"]),
            wert=data.get("wert"),
            seit_mindestens_s=float(data.get("seit_mindestens_s", 0.0)),
            attribut=str(data["attribut"]) if data.get("attribut") else None,
            veraltet_nach_s=float(data.get("veraltet_nach_s", 0.0)),
            unschaerfe=float(data.get("unschaerfe", 0.0)),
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
    # Kantengewicht, wenn die Quelle NICHT zutrifft (0 = zählt dann nicht)
    punkte_nein: float = 0.0
    # Hinweise derselben Gruppe messen dasselbe: es zählt nur der stärkste
    gruppe: str | None = None
    # Voraussetzung: Die Kante zählt nur, soweit diese Quellen zutreffen (anteilig nach
    # Wahrscheinlichkeit). So wird aus Knoten ein Netz: „erst wenn A gilt, ist B interessant“.
    nur_wenn: list[Bedingt] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Hinweis:
        return cls(
            id=str(data["id"]),
            frage=str(data["frage"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            punkte=float(data["punkte"]),
            aktiv=bool(data.get("aktiv", True)),
            lernbar=bool(data.get("lernbar", False)),
            herkunft=str(data.get("herkunft", "von Hand")),
            punkte_nein=float(data.get("punkte_nein", 0.0)),
            gruppe=str(data["gruppe"]) if data.get("gruppe") else None,
            nur_wenn=[Bedingt.from_dict(b) for b in data.get("nur_wenn") or []],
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
            bedingung=_bedingung(data),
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
    ueberzaehlig: float = ORT_GEWICHTE["ueberzaehlig"]  # Bilanz: eine Figur mehr als bekannte Bewohner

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
    gruppe: str | None = None  # je Raum zählt aus einer Gruppe nur der stärkste

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> OrtHinweis:
        return cls(
            id=str(data["id"]),
            ortsfrage=str(data["ortsfrage"]),
            raum=str(data["raum"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            punkte=float(data["punkte"]),
            aktiv=bool(data.get("aktiv", True)),
            herkunft=str(data.get("herkunft", "von Hand")),
            auch=[Bedingt.from_dict(b) for b in data.get("auch", [])],
            gruppe=str(data["gruppe"]) if data.get("gruppe") else None,
        )


@dataclass
class Merkmal:
    """Ein benanntes Zwischensignal (Ja/Nein), das andere Knoten als Quelle nutzen.

    Arten:
    - bedingung: Quelle + Bedingung; mit nachwirkung_s bleibt es so lange wahr,
      nachdem die Bedingung endete („Tür war in den letzten 2 Minuten offen“).
    - mindestens: von den Teilen treffen mindestens `anzahl` zu; ein Teil zählt
      noch innerhalb_s Sekunden, nachdem er zutraf („2 von 3 in 3 Minuten“).
    - zaehler: die Bedingung wurde innerhalb_s Sekunden mindestens `anzahl` Mal wahr.
    - folge (Muster): die Teile treten der Reihe nach ein, jeder höchstens innerhalb_s
      nach dem vorigen. `streng`: ein Schritt muss nach dem vorigen NEU wahr werden;
      sonst darf er schon wahr sein. Trifft ein Eintrag aus `ohne` zu, beginnt die
      Folge von vorn. Erkannt bleibt sie nachwirkung_s lang wahr.
    - uhrzeit: zwischen `von` und `bis` (Ortszeit, auch über Mitternacht), an den
      Wochentagen `tage` (0 = Montag; leer = alle).
    """

    id: str
    name: str
    art: str = "bedingung"
    beschreibung: str = ""
    quelle: str = ""
    bedingung: Bedingung = field(default_factory=lambda: Bedingung.from_dict(_STANDARD_BEDINGUNG))
    teile: list[Bedingt] = field(default_factory=list)
    anzahl: int = 1
    innerhalb_s: float = 0.0
    nachwirkung_s: float = 0.0
    aktiv: bool = True
    herkunft: str = "von Hand"
    ohne: list[Bedingt] = field(default_factory=list)
    streng: bool = False
    von: str = ""
    bis: str = ""
    tage: list[int] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Merkmal:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            art=str(data.get("art", "bedingung")),
            beschreibung=str(data.get("beschreibung", "")),
            quelle=str(data.get("quelle", "")),
            bedingung=_bedingung(data),
            teile=[Bedingt.from_dict(b) for b in data.get("teile", [])],
            anzahl=int(data.get("anzahl", 1)),
            innerhalb_s=float(data.get("innerhalb_s", 0.0)),
            nachwirkung_s=float(data.get("nachwirkung_s", 0.0)),
            aktiv=bool(data.get("aktiv", True)),
            herkunft=str(data.get("herkunft", "von Hand")),
            ohne=[Bedingt.from_dict(b) for b in data.get("ohne", [])],
            streng=bool(data.get("streng", False)),
            von=str(data.get("von", "")),
            bis=str(data.get("bis", "")),
            tage=[int(t) for t in data.get("tage", [])],
        )


@dataclass
class Anker:
    """Ein sicherer Moment: Trifft die Bedingung neu zu, steht die Wahrheit eines Knotens fest.

    Beispiel: Taste am Bett gedrückt → Ortsfrage „person_raum“ ist „schlafzimmer“.
    Jeder Anker liefert einen Prüfpunkt (was meinte HomeBrain unmittelbar davor?)
    und, mit `wirkt`, eine Bestätigung für den Knoten.
    """

    id: str
    name: str
    quelle: str
    bedingung: Bedingung
    knoten: str  # Frage, Ortsfrage oder Zustandsknoten
    wert: str  # on/off, Raum, weg oder Wert des Zustandsknotens
    wirkt: bool = True
    aktiv: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Anker:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            knoten=str(data["knoten"]),
            wert=str(data["wert"]),
            wirkt=bool(data.get("wirkt", True)),
            aktiv=bool(data.get("aktiv", True)),
        )


@dataclass
class Gewohnheit:
    """Was um diese Uhrzeit üblich ist: 24 Wahrscheinlichkeiten (je Stunde, Ortszeit).

    Zählt als Kante in den Knoten: bei Fragen für Ja/Nein, bei Ortsfragen und
    Zustandsknoten für den Wert `wert`. Gelernt aus dem Verlauf, hier sichtbar und änderbar.
    """

    id: str
    knoten: str
    wert: str = "on"
    tagtyp: str = "alle"  # alle | werktag | wochenende
    stunden: list[float] = field(default_factory=lambda: [0.5] * 24)
    gewicht: float = 1.0
    aktiv: bool = True
    herkunft: str = "von Hand"

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Gewohnheit:
        return cls(
            id=str(data["id"]),
            knoten=str(data["knoten"]),
            wert=str(data.get("wert", "on")),
            tagtyp=str(data.get("tagtyp", "alle")),
            stunden=[float(x) for x in data.get("stunden", [0.5] * 24)],
            gewicht=float(data.get("gewicht", 1.0)),
            aktiv=bool(data.get("aktiv", True)),
            herkunft=str(data.get("herkunft", "von Hand")),
        )


@dataclass
class Tor:
    """Ein Weg im Zustandsknoten, der nur offen ist, wenn die Bedingung zutrifft."""

    von: str
    nach: str
    quelle: str
    bedingung: Bedingung
    name: str = ""
    faktor_zu: float = 0.0  # so stark ist der Weg bei geschlossenem Tor (0 = gesperrt)
    faktor_offen: float = 1.0  # so stark bei offenem Tor (größer = wahrscheinlicher als andere Wege)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Tor:
        return cls(
            von=str(data["von"]),
            nach=str(data["nach"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            name=str(data.get("name") or data["quelle"]),
            faktor_zu=float(data.get("faktor_zu", 0.0)),
            faktor_offen=float(data.get("faktor_offen", 1.0)),
        )


@dataclass
class Beobachtung:
    """Eine gewichtete Kante in einen Zustandsknoten.

    Trifft die Quelle zu, ist das `trifft`-wahrscheinlich, wenn der Zustand `wert`
    ist, und `sonst`-wahrscheinlich bei jedem anderen Wert. Mit `ursache` sagt die
    Quelle nur dann etwas, wenn diese verborgene Ursache zutrifft.
    """

    id: str
    name: str
    quelle: str
    bedingung: Bedingung
    wert: str
    trifft: float = 0.8
    sonst: float = 0.2
    ursache: str | None = None
    aktiv: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Beobachtung:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            wert=str(data["wert"]),
            trifft=float(data.get("trifft", 0.8)),
            sonst=float(data.get("sonst", 0.2)),
            ursache=str(data["ursache"]) if data.get("ursache") else None,
            aktiv=bool(data.get("aktiv", True)),
        )


@dataclass
class Loslassen:
    """Ein Auslöser, der die Erinnerung eines Zustandsknotens loslässt.

    Wird die Bedingung wahr (Wechsel von nicht wahr zu wahr), vergisst der Knoten,
    was er wusste: ohne `nach` steht er danach auf „weiß nicht“ (alle Werte gleich),
    mit `nach` auf diesem Wert. Danach rechnen Beobachtungen wie gewohnt weiter.
    """

    id: str
    name: str
    quelle: str
    bedingung: Bedingung
    nach: str = ""  # leer = weiß nicht
    aktiv: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Loslassen:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            quelle=str(data["quelle"]),
            bedingung=_bedingung(data),
            nach=str(data.get("nach") or ""),
            aktiv=bool(data.get("aktiv", True)),
        )


@dataclass
class Ursache:
    """Verborgene Ja/Nein-Ursache eines Zustandsknotens, z. B. „Halsband am Hund“."""

    id: str
    name: str
    anfangs: float = 0.9  # Wahrscheinlichkeit zu Beginn
    wechsel_pro_stunde: float = 0.2  # wie oft sie im Schnitt kippt

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Ursache:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            anfangs=float(data.get("anfangs", 0.9)),
            wechsel_pro_stunde=float(data.get("wechsel_pro_stunde", 0.2)),
        )


@dataclass
class Zustand:
    """Knoten mit mehreren Werten, der sich nur entlang erlaubter Wege ändert.

    Gerechnet wird als Filter über die Zeit: Der Zustand bleibt im Schnitt
    `verweildauer_s`, wechselt nur auf erlaubten `wege` (fehlt ein Wert, sind alle
    Ziele erlaubt), `tore` öffnen oder sperren einzelne Wege, `beobachtungen`
    sind die gewichteten Kanten. Anhaltende Beobachtungen zählen einmal je `takt_s`.
    `loslassen` sind Auslöser, die die Erinnerung löschen; mit `verfall_s` > 0
    verblasst sie zudem mit der Zeit zu „weiß nicht“ (Halbwertszeit etwa 0,7 × verfall_s).
    """

    id: str
    name: str
    werte: list[str] = field(default_factory=list)
    beschreibung: str = ""
    verweildauer_s: float = 600.0
    wege: dict[str, list[str]] = field(default_factory=dict)
    tore: list[Tor] = field(default_factory=list)
    beobachtungen: list[Beobachtung] = field(default_factory=list)
    ursachen: list[Ursache] = field(default_factory=list)
    loslassen: list[Loslassen] = field(default_factory=list)
    verfall_s: float = 0.0  # 0 = kein Verblassen
    takt_s: float = 60.0
    min_wahrscheinlichkeit: float = 0.4
    wechsel_abstand: float = 0.15
    mindestdauer_s: float = 5.0
    aktiv: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Zustand:
        return cls(
            id=str(data["id"]),
            name=str(data.get("name") or data["id"]),
            werte=[str(w) for w in data.get("werte", [])],
            beschreibung=str(data.get("beschreibung", "")),
            verweildauer_s=float(data.get("verweildauer_s", 600.0)),
            wege={str(k): [str(x) for x in v] for k, v in (data.get("wege") or {}).items()},
            tore=[Tor.from_dict(t) for t in data.get("tore", [])],
            beobachtungen=[Beobachtung.from_dict(b) for b in data.get("beobachtungen", [])],
            ursachen=[Ursache.from_dict(u) for u in data.get("ursachen", [])],
            loslassen=[Loslassen.from_dict(x) for x in data.get("loslassen", [])],
            verfall_s=float(data.get("verfall_s", 0.0)),
            takt_s=float(data.get("takt_s", 60.0)),
            min_wahrscheinlichkeit=float(data.get("min_wahrscheinlichkeit", 0.4)),
            wechsel_abstand=float(data.get("wechsel_abstand", 0.15)),
            mindestdauer_s=float(data.get("mindestdauer_s", 5.0)),
            aktiv=bool(data.get("aktiv", True)),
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
    merkmale: list[Merkmal] = field(default_factory=list)
    zustaende: list[Zustand] = field(default_factory=list)
    anker: list[Anker] = field(default_factory=list)
    gewohnheiten: list[Gewohnheit] = field(default_factory=list)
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
            merkmale=[Merkmal.from_dict(m) for m in data.get("merkmale", [])],
            zustaende=[Zustand.from_dict(z) for z in data.get("zustaende", [])],
            anker=[Anker.from_dict(a) for a in data.get("anker", [])],
            gewohnheiten=[Gewohnheit.from_dict(g) for g in data.get("gewohnheiten", [])],
            raumwechsel=[str(r) for r in data.get("raumwechsel", [])],
            geaendert_von=str(data.get("geaendert_von", "")),
            grund=str(data.get("grund", "")),
        )

    def ortsfrage(self, ortsfrage_id: str) -> Ortsfrage | None:
        return next((o for o in self.ortsfragen if o.id == ortsfrage_id), None)

    def orthinweise_fuer(self, ortsfrage_id: str) -> list[OrtHinweis]:
        return [h for h in self.orthinweise if h.ortsfrage == ortsfrage_id and h.aktiv]

    def zustand(self, zustand_id: str) -> Zustand | None:
        return next((z for z in self.zustaende if z.id == zustand_id), None)

    def gewohnheiten_fuer(self, knoten: str) -> list[Gewohnheit]:
        return [g for g in self.gewohnheiten if g.knoten == knoten and g.aktiv]

    def merkmal(self, merkmal_id: str) -> Merkmal | None:
        return next((m for m in self.merkmale if m.id == merkmal_id), None)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def kanten(self) -> list[tuple[tuple[str, str], str, str, Bedingung]]:
        """Alle Verbindungen ins Netz: (Knoten, Klartext-Ort, Quelle, Bedingung)."""
        k: list[tuple[tuple[str, str], str, str, Bedingung]] = []
        for h in self.hinweise:
            k.append((("frage", h.frage), f"Hinweis {h.id!r}", h.quelle, h.bedingung))
            for b in h.nur_wenn:
                k.append((("frage", h.frage), f"Hinweis {h.id!r} (nur wenn)", b.quelle, b.bedingung))
        for o in self.ortsfragen:
            for b in [*o.weg, *o.ausschluss_ausser]:
                k.append((("ortsfrage", o.id), f"Ortsfrage {o.id!r}", b.quelle, b.bedingung))
        for h in self.orthinweise:
            k.append((("ortsfrage", h.ortsfrage), f"Ort-Hinweis {h.id!r}", h.quelle, h.bedingung))
            for b in h.auch:
                k.append((("ortsfrage", h.ortsfrage), f"Ort-Hinweis {h.id!r} (auch)", b.quelle, b.bedingung))
        for m in self.merkmale:
            if m.art in ("mindestens", "folge"):
                for b in [*m.teile, *m.ohne]:
                    k.append((("merkmal", m.id), f"Merkmal {m.id!r}", b.quelle, b.bedingung))
            elif m.art != "uhrzeit":
                k.append((("merkmal", m.id), f"Merkmal {m.id!r}", m.quelle, m.bedingung))
        for z in self.zustaende:
            for t in z.tore:
                k.append((("zustand", z.id), f"Zustand {z.id!r} (Tor)", t.quelle, t.bedingung))
            for bo in z.beobachtungen:
                k.append((("zustand", z.id), f"Beobachtung {bo.id!r}", bo.quelle, bo.bedingung))
            for lo in z.loslassen:
                k.append((("zustand", z.id), f"Loslassen {lo.id!r}", lo.quelle, lo.bedingung))
        return k

    def _ziel(self, quelle: str) -> tuple[str, str] | None:
        """Knoten, auf den eine Quelle zeigt (None bei fremden Entitäten oder Unbekanntem).

        Auch die eigenen Entitäten von HomeBrain zählen als Verweis
        (binary_sensor.homebrain_<frage>, sensor.homebrain_<ortsfrage>): Sonst
        könnte ein Kreis über den Umweg einer Entität unbemerkt hin und her kippen.
        """
        art, ziel = verweis(quelle)
        if art == "entitaet":
            domaene, _, objekt = quelle.partition(".")
            if objekt.startswith(_EIGEN):
                kennung = objekt.removeprefix(_EIGEN)
                if domaene == "binary_sensor" and self.frage(kennung):
                    return ("frage", kennung)
                if domaene == "sensor" and self.ortsfrage(kennung):
                    return ("ortsfrage", kennung)
                if domaene == "sensor" and self.zustand(kennung):
                    return ("zustand", kennung)
            return None
        if art == VERWEIS_MERKMAL and self.merkmal(ziel):
            return ("merkmal", ziel)
        if art == VERWEIS_SCHLUSS:
            if self.frage(ziel):
                return ("frage", ziel)
            if self.ortsfrage(ziel):
                return ("ortsfrage", ziel)
            if self.zustand(ziel):
                return ("zustand", ziel)
        return None

    def reihenfolge(self) -> tuple[list[tuple[str, str]], list[str]]:
        """Rechenreihenfolge des Netzes: jeder Knoten nach seinen Quellen.

        Bei Gleichstand bleibt die Reihenfolge der Listen (Merkmale, Fragen,
        Ortsfragen). Gibt (Reihenfolge, Fehler) zurück; ein Fehler heißt Kreis.
        """
        knoten = (
            [("merkmal", m.id) for m in self.merkmale]
            + [("frage", f.id) for f in self.fragen]
            + [("ortsfrage", o.id) for o in self.ortsfragen]
            + [("zustand", z.id) for z in self.zustaende]
        )
        abh: dict[tuple[str, str], set[tuple[str, str]]] = {n: set() for n in knoten}
        for n, _wo, quelle, _b in self.kanten():
            ziel = self._ziel(quelle)
            if ziel is not None and n in abh:
                abh[n].add(ziel)
        for o in self.ortsfragen:
            abh[("ortsfrage", o.id)] |= {("ortsfrage", a) for a in o.ausschluss if self.ortsfrage(a)}
        fertig: list[tuple[str, str]] = []
        erledigt: set[tuple[str, str]] = set()
        rest = list(dict.fromkeys(knoten))
        while rest:
            bereit = next((n for n in rest if abh[n] <= erledigt), None)
            if bereit is None:
                kreis = " → ".join(f"{a} {i}" for a, i in _kreis(abh, rest))
                return fertig, [
                    f"Kreis im Netz (ein Knoten hängt über Umwege von sich selbst ab): {kreis}. "
                    "Eine der Verbindungen auf diesem Weg muss weg."
                ]
            fertig.append(bereit)
            erledigt.add(bereit)
            rest.remove(bereit)
        return fertig, []

    def wurzeln(self, quelle: str, _besucht: frozenset[str] = frozenset()) -> frozenset[str]:
        """Auf welchen Entitäten eine Quelle letztlich beruht (durch alle Verweise hindurch)."""
        ziel = self._ziel(quelle)
        if ziel is None:
            return frozenset({quelle}) if verweis(quelle)[0] == "entitaet" else frozenset()
        if quelle in _besucht:  # Kreis: meldet validate()
            return frozenset()
        besucht = _besucht | {quelle}
        art = ziel[0]
        quellen = [q for n, _w, q, _b in self.kanten() if n == ziel]
        if art == "ortsfrage":
            quellen += [r.belegt for r in self.raeume]
        return frozenset().union(*(self.wurzeln(q, besucht) for q in quellen))

    def _grund(self, quelle: str, _besucht: frozenset[str] = frozenset()) -> frozenset[str]:
        """Was eine Kante liest: Entitäten (durch Merkmale hindurch), Schlüsse als sie selbst."""
        ziel = self._ziel(quelle)
        if ziel is None:
            return frozenset({quelle}) if verweis(quelle)[0] == "entitaet" else frozenset()
        if ziel[0] != "merkmal":
            return frozenset({f"{ziel[0]} {ziel[1]}"})
        if quelle in _besucht:
            return frozenset()
        quellen = [q for n, _w, q, _b in self.kanten() if n == ziel]
        return frozenset().union(*(self._grund(q, _besucht | {quelle}) for q in quellen))

    def _liest(self, quelle: str, bedingung: Bedingung) -> tuple[str, Bedingung]:
        """Quelle und Bedingung, die eine Kante wirklich prüft: Ein einfaches Merkmal („Telefon daheim“)
        wird durch seine eigene Bedingung ersetzt, damit Gegensätze dahinter erkennbar sind."""
        art, kennung = verweis(quelle)
        m = self.merkmal(kennung) if art == VERWEIS_MERKMAL else None
        if (
            m is not None
            and m.art == "bedingung"
            and m.quelle
            and bedingung.art == "zustand_ist"
            and str(bedingung.wert) == "on"
        ):
            return m.quelle, m.bedingung
        return quelle, bedingung

    def doppelte(self) -> list[tuple[tuple[str, str], tuple[str, str], frozenset[str]]]:
        """Paare von Kanten, die dieselbe Beobachtung zweimal zählen: ((art, id), (art, id), gemeinsam).

        Zwei Kanten in denselben Knoten (bei Ortsfragen: in denselben Raum), die
        auf derselben Beobachtung beruhen, ohne gemeinsame `gruppe`.

        Zwei Kanten, die nie zugleich zählen können (etwa „Telefon daheim“ und „Telefon weg“, oder mit
        Voraussetzungen, die sich ausschließen), sind keine Doppelzählung.

        Verglichen wird nur, was eine Kante selbst liest: die Entität oder, durch
        Merkmale hindurch, deren Entitäten. Fragen, Ortsfragen und Zustände sind
        eigene Schlüsse und zählen als eine Beobachtung für sich; was unter ihnen
        liegt, wird nicht verfolgt (sonst meldet jedes größere Netz Hunderte Paare).
        """
        stapel: dict[tuple[str, ...], list[Any]] = {}
        for h in self.hinweise:
            if h.aktiv:
                stapel.setdefault(("frage", h.frage), []).append(
                    (
                        ("hinweis", h.id),
                        h.gruppe,
                        self._grund(h.quelle),
                        [self._liest(h.quelle, h.bedingung), *_paare(h.nur_wenn)],
                    )
                )
        for oh in self.orthinweise:
            if oh.aktiv:
                stapel.setdefault(("ortsfrage", oh.ortsfrage, oh.raum), []).append(
                    (
                        ("orthinweis", oh.id),
                        oh.gruppe,
                        self._grund(oh.quelle),
                        [self._liest(oh.quelle, oh.bedingung), *_paare(oh.auch)],
                    )
                )
        aus = []
        for liste in stapel.values():
            for i, (a, gruppe_a, w_a, bed_a) in enumerate(liste):
                for b, gruppe_b, w_b, bed_b in liste[i + 1 :]:
                    gemeinsam = w_a & w_b
                    if (
                        gemeinsam
                        and not (gruppe_a and gruppe_a == gruppe_b)
                        and not _nie_zugleich(bed_a, bed_b)
                    ):
                        aus.append((a, b, gemeinsam))
        return aus

    def warnungen(self) -> list[str]:
        """Hinweise auf mögliche Doppelzählung (kein Fehler, das Regelwerk gilt trotzdem).

        Abhilfe: beide Kanten in eine gemeinsame `gruppe` legen oder eine entfernen.
        """
        name = {"hinweis": "Hinweis", "orthinweis": "Ort-Hinweis"}
        return [
            f"{name[a[0]]} {a[1]!r} und {name[b[0]]} {b[1]!r} beruhen beide auf {', '.join(sorted(g))}: "
            "zählt doppelt (gemeinsame gruppe setzen?)"
            for a, b, g in self.doppelte()
        ]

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
            if not 0 <= f.wartezeit(True) <= MINDESTDAUER_MAX_S:
                fehler.append(f"Frage {f.id!r}: mindestdauer_ja_s außerhalb 0-{MINDESTDAUER_MAX_S}")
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
            fehler += _pruefe_unschaerfe(f"Hinweis {h.id!r}", h.bedingung)
            if not PUNKTE_MIN <= h.punkte <= PUNKTE_MAX:
                fehler.append(f"Hinweis {h.id!r}: punkte außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}")
        for h in self.hinweise:
            if not PUNKTE_MIN <= h.punkte_nein <= PUNKTE_MAX:
                fehler.append(f"Hinweis {h.id!r}: punkte_nein außerhalb {PUNKTE_MIN}-{PUNKTE_MAX}")
            if len(h.nur_wenn) > MAX_NUR_WENN:
                fehler.append(f"Hinweis {h.id!r}: höchstens {MAX_NUR_WENN} Voraussetzungen (nur_wenn)")
            for b in h.nur_wenn:
                fehler.extend(_pruefe_bedingt(f"Hinweis {h.id!r} (nur wenn)", b))
        fehler.extend(self._validate_orte(ids, hids))
        fehler.extend(self._validate_netz())
        return fehler

    def _validate_netz(self) -> list[str]:
        """Merkmale, Verweise auf andere Knoten und Kreise."""
        fehler: list[str] = []
        if len(self.merkmale) > MAX_MERKMALE:
            fehler.append(f"Zu viele Merkmale ({len(self.merkmale)} > {MAX_MERKMALE})")
        mids: set[str] = set()
        for m in self.merkmale:
            wo = f"Merkmal {m.id!r}"
            if not _ID.match(m.id):
                fehler.append(f"{wo}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if m.id in mids:
                fehler.append(f"{wo}: Kennung doppelt")
            mids.add(m.id)
            if m.art not in MERKMAL_ARTEN:
                fehler.append(f"{wo}: art muss {', '.join(MERKMAL_ARTEN)} sein")
                continue
            if m.art == "uhrzeit":
                if not (_UHR.match(m.von) and _UHR.match(m.bis)):
                    fehler.append(f"{wo}: von und bis als HH:MM angeben")
                if any(not 0 <= t <= 6 for t in m.tage):
                    fehler.append(f"{wo}: tage sind 0 (Montag) bis 6 (Sonntag)")
            elif m.art in ("mindestens", "folge"):
                if not m.teile:
                    fehler.append(f"{wo}: braucht Teile")
                elif m.art == "mindestens" and not 1 <= m.anzahl <= len(m.teile):
                    fehler.append(f"{wo}: anzahl muss zwischen 1 und {len(m.teile)} liegen")
                elif m.art == "folge" and len(m.teile) < 2:
                    fehler.append(f"{wo}: eine Folge braucht mindestens 2 Schritte")
                for b in [*m.teile, *m.ohne]:
                    fehler.extend(_pruefe_bedingt(wo, b))
            else:
                if not m.quelle:
                    fehler.append(f"{wo}: braucht eine Quelle")
                    continue
                else:
                    fehler.extend(_pruefe_bedingt(wo, Bedingt(m.name, m.quelle, m.bedingung)))
                if m.art == "zaehler" and (m.anzahl < 1 or m.innerhalb_s <= 0):
                    fehler.append(f"{wo}: Zähler braucht anzahl >= 1 und ein Zeitfenster innerhalb_s")
            for feld in ("innerhalb_s", "nachwirkung_s"):
                if not 0 <= getattr(m, feld) <= NACHWIRKUNG_MAX_S:
                    fehler.append(f"{wo}: {feld} außerhalb 0-{NACHWIRKUNG_MAX_S}")
        fehler.extend(self._validate_zustaende())
        raeume = {r.id for r in self.raeume} | {ORT_WEG, ORT_UNBEKANNT}
        verweise = [(wo, q, b) for _n, wo, q, b in self.kanten()]
        verweise += [(f"Anker {a.id!r}", a.quelle, a.bedingung) for a in self.anker]
        for wo, quelle, b in verweise:
            if not 0 <= b.veraltet_nach_s <= SEIT_MINDESTENS_MAX_S:
                fehler.append(f"{wo}: veraltet_nach_s außerhalb 0-{SEIT_MINDESTENS_MAX_S}")
            art, ziel = verweis(quelle)
            if art == "entitaet":
                continue
            if b.seit_mindestens_s:
                fehler.append(f"{wo}: seit_mindestens_s gilt nur für Entitäten, nicht für {quelle!r}")
            if art == VERWEIS_MERKMAL:
                if not self.merkmal(ziel):
                    fehler.append(f"{wo}: Merkmal {ziel!r} gibt es nicht")
                elif b.art not in ("zustand_ist", "zustand_nicht") or str(b.wert) not in _JA_NEIN:
                    fehler.append(f"{wo}: ein Merkmal ist an oder aus (zustand_ist/zustand_nicht on/off)")
            elif self.frage(ziel):
                if b.art in ("zustand_ist", "zustand_nicht") and str(b.wert) not in _JA_NEIN:
                    fehler.append(f"{wo}: eine Frage ist on/off (oder Prozent mit zahl_ueber/zahl_unter)")
            elif self.ortsfrage(ziel):
                if b.art not in ("zustand_ist", "zustand_nicht") or str(b.wert) not in raeume:
                    fehler.append(f"{wo}: bei einer Ortsfrage zustand_ist/zustand_nicht mit Raum oder weg")
            elif (z := self.zustand(ziel)) is not None:
                if b.art not in ("zustand_ist", "zustand_nicht"):
                    fehler.append(f"{wo}: bei einem Zustandsknoten zustand_ist/zustand_nicht")
                elif b.attribut:
                    if b.attribut not in {u.id for u in z.ursachen} or str(b.wert) not in _JA_NEIN:
                        fehler.append(f"{wo}: Ursache {b.attribut!r} gibt es in {ziel!r} nicht (Wert on/off)")
                elif str(b.wert) not in [*z.werte, ORT_UNBEKANNT]:
                    fehler.append(f"{wo}: {ziel!r} hat keinen Wert {b.wert!r}")
            else:
                fehler.append(f"{wo}: Schluss {ziel!r} gibt es nicht (Frage, Ortsfrage, Zustandsknoten)")
        fehler.extend(self._validate_anker_gewohnheiten(raeume))
        fehler.extend(self.reihenfolge()[1])
        return fehler

    def werte_von(self, knoten: str) -> list[str] | None:
        """Welche Werte ein Knoten annehmen kann (None = Knoten gibt es nicht)."""
        if self.frage(knoten):
            return list(_JA_NEIN)
        if self.ortsfrage(knoten):
            return [r.id for r in self.raeume] + [ORT_WEG]
        if (z := self.zustand(knoten)) is not None:
            return list(z.werte)
        return None

    def _validate_zustaende(self) -> list[str]:
        fehler: list[str] = []
        if len(self.zustaende) > MAX_ZUSTAENDE:
            fehler.append(f"Zu viele Zustandsknoten ({len(self.zustaende)} > {MAX_ZUSTAENDE})")
        vergeben = {f.id for f in self.fragen} | {o.id for o in self.ortsfragen}
        for z in self.zustaende:
            wo = f"Zustand {z.id!r}"
            if not _ID.match(z.id):
                fehler.append(f"{wo}: Kennung nur a-z, 0-9, _ (2-50 Zeichen)")
            if z.id in vergeben:
                fehler.append(f"{wo}: Kennung doppelt (auch nicht gleich einer Frage oder Ortsfrage)")
            vergeben.add(z.id)
            if not 2 <= len(z.werte) <= MAX_WERTE or len(set(z.werte)) != len(z.werte):
                fehler.append(f"{wo}: braucht 2 bis {MAX_WERTE} verschiedene Werte")
            if any(not _ID.match(w) or w == ORT_UNBEKANNT for w in z.werte):
                fehler.append(f"{wo}: Werte nur a-z, 0-9, _ (2-50 Zeichen), nicht „unbekannt“")
            if not 10 <= z.verweildauer_s <= SEIT_MINDESTENS_MAX_S:
                fehler.append(f"{wo}: verweildauer_s außerhalb 10-{SEIT_MINDESTENS_MAX_S}")
            if not 5 <= z.takt_s <= 3600:
                fehler.append(f"{wo}: takt_s außerhalb 5-3600")
            if not 0 <= z.min_wahrscheinlichkeit <= 0.95 or not 0 <= z.wechsel_abstand <= 0.5:
                fehler.append(f"{wo}: min_wahrscheinlichkeit 0-0.95, wechsel_abstand 0-0.5")
            if not 0 <= z.mindestdauer_s <= MINDESTDAUER_MAX_S:
                fehler.append(f"{wo}: mindestdauer_s außerhalb 0-{MINDESTDAUER_MAX_S}")
            for von, ziele in z.wege.items():
                if von not in z.werte or any(n not in z.werte or n == von for n in ziele):
                    fehler.append(f"{wo}: Weg von {von!r} nennt unbekannte Werte")
            if len(z.ursachen) > MAX_URSACHEN:
                fehler.append(f"{wo}: höchstens {MAX_URSACHEN} Ursachen")
            uids = [u.id for u in z.ursachen]
            for u in z.ursachen:
                if not _ID.match(u.id) or uids.count(u.id) > 1:
                    fehler.append(f"{wo}: Ursache {u.id!r}: Kennung ungültig oder doppelt")
                if not 0 < u.anfangs < 1 or not 0 <= u.wechsel_pro_stunde <= 60:
                    fehler.append(f"{wo}: Ursache {u.id!r}: anfangs 0-1, wechsel_pro_stunde 0-60")
            for t in z.tore:
                if t.von not in z.werte or t.nach not in z.werte or t.von == t.nach:
                    fehler.append(f"{wo}: Tor {t.name!r} nennt unbekannte Werte")
                if not 0 <= t.faktor_zu <= 100 or not 0 <= t.faktor_offen <= 100:
                    fehler.append(f"{wo}: Tor {t.name!r}: Faktoren 0-100")
                fehler.extend(_pruefe_bedingt(wo, Bedingt(t.name, t.quelle, t.bedingung)))
            bids: set[str] = set()
            for bo in z.beobachtungen:
                wob = f"{wo}, Beobachtung {bo.id!r}"
                if not _ID.match(bo.id) or bo.id in bids:
                    fehler.append(f"{wob}: Kennung ungültig oder doppelt")
                bids.add(bo.id)
                if bo.wert not in z.werte:
                    fehler.append(f"{wob}: Wert {bo.wert!r} gibt es nicht")
                if not (0.01 <= bo.trifft <= 0.99 and 0.01 <= bo.sonst <= 0.99):
                    fehler.append(f"{wob}: trifft und sonst zwischen 0.01 und 0.99")
                if bo.ursache and bo.ursache not in uids:
                    fehler.append(f"{wob}: Ursache {bo.ursache!r} gibt es nicht")
                fehler.extend(_pruefe_bedingt(wob, Bedingt(bo.name, bo.quelle, bo.bedingung)))
            if len(z.loslassen) > MAX_LOSLASSEN:
                fehler.append(f"{wo}: höchstens {MAX_LOSLASSEN} Auslöser zum Loslassen")
            for lo in z.loslassen:
                wol = f"{wo}, Loslassen {lo.id!r}"
                if not _ID.match(lo.id) or lo.id in bids:
                    fehler.append(f"{wol}: Kennung ungültig oder doppelt")
                bids.add(lo.id)
                if lo.nach and lo.nach not in z.werte:
                    fehler.append(f"{wol}: Wert {lo.nach!r} gibt es nicht")
                fehler.extend(_pruefe_bedingt(wol, Bedingt(lo.name, lo.quelle, lo.bedingung)))
            if z.verfall_s and not 60 <= z.verfall_s <= VERFALL_MAX_S:
                fehler.append(f"{wo}: verfall_s ist 0 (aus) oder 60-{VERFALL_MAX_S}")
        return fehler

    def _validate_anker_gewohnheiten(self, raeume: set[str]) -> list[str]:
        fehler: list[str] = []
        if len(self.anker) > MAX_ANKER:
            fehler.append(f"Zu viele Anker ({len(self.anker)} > {MAX_ANKER})")
        if len(self.gewohnheiten) > MAX_GEWOHNHEITEN:
            fehler.append(f"Zu viele Gewohnheiten ({len(self.gewohnheiten)} > {MAX_GEWOHNHEITEN})")
        ids: set[str] = set()
        for a in self.anker:
            wo = f"Anker {a.id!r}"
            if not _ID.match(a.id) or a.id in ids:
                fehler.append(f"{wo}: Kennung ungültig oder doppelt")
            ids.add(a.id)
            fehler.extend(_pruefe_bedingt(wo, Bedingt(a.name, a.quelle, a.bedingung)))
            werte = self.werte_von(a.knoten)
            if werte is None:
                fehler.append(f"{wo}: Knoten {a.knoten!r} gibt es nicht")
            elif a.wert not in werte:
                fehler.append(f"{wo}: {a.knoten!r} hat keinen Wert {a.wert!r}")
        ids = set()
        for g in self.gewohnheiten:
            wo = f"Gewohnheit {g.id!r}"
            if not _ID.match(g.id) or g.id in ids:
                fehler.append(f"{wo}: Kennung ungültig oder doppelt")
            ids.add(g.id)
            werte = self.werte_von(g.knoten)
            if werte is None:
                fehler.append(f"{wo}: Knoten {g.knoten!r} gibt es nicht")
            elif g.wert not in werte:
                fehler.append(f"{wo}: {g.knoten!r} hat keinen Wert {g.wert!r}")
            if g.tagtyp not in TAGTYPEN:
                fehler.append(f"{wo}: tagtyp muss {', '.join(TAGTYPEN)} sein")
            if len(g.stunden) != 24 or any(not 0 <= x <= 1 for x in g.stunden):
                fehler.append(f"{wo}: stunden braucht 24 Werte zwischen 0 und 1")
            if not 0 <= g.gewicht <= PUNKTE_MAX:
                fehler.append(f"{wo}: gewicht außerhalb 0-{PUNKTE_MAX}")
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
        q |= {b.quelle for h in self.hinweise if h.aktiv for b in h.nur_wenn}
        q |= {r.belegt for r in self.raeume}
        q |= {h.quelle for h in self.orthinweise if h.aktiv}
        q |= {b.quelle for h in self.orthinweise if h.aktiv for b in h.auch}
        q |= set(self.raumwechsel)
        for o in self.ortsfragen:
            q |= {b.quelle for b in [*o.weg, *o.ausschluss_ausser]}
        for m in self.merkmale:
            if m.aktiv:
                q |= {m.quelle} if m.quelle else set()
                q |= {b.quelle for b in [*m.teile, *m.ohne]}
        for z in self.zustaende:
            if z.aktiv:
                q |= {t.quelle for t in z.tore} | {b.quelle for b in z.beobachtungen if b.aktiv}
                q |= {x.quelle for x in z.loslassen if x.aktiv}
        q |= {a.quelle for a in self.anker if a.aktiv}
        return {x for x in q if verweis(x)[0] == "entitaet"}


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
    fehler += _pruefe_unschaerfe(wo, b.bedingung)
    return fehler


def _pruefe_unschaerfe(wo: str, b: Bedingung) -> list[str]:
    if b.unschaerfe < 0:
        return [f"{wo}: unschaerfe darf nicht negativ sein"]
    if b.unschaerfe > 0 and b.art not in ("zahl_ueber", "zahl_unter"):
        return [f"{wo}: unschaerfe gibt es nur bei zahl_ueber und zahl_unter"]
    return []
