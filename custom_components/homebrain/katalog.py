"""Sensorkatalog: welche Quellen ein Regelwerk nutzen kann.

Reine Funktionen ohne Home Assistant. Der Katalog ist die Grundlage, mit der
ein KI-Dienst Regelwerke vorschlägt. Für die KI wird er anonymisiert: echte
Kennungen und Namen werden durch Platzhalter ersetzt (q001, q002 …). Die
Zuordnung bleibt in Home Assistant und wird nur dort wieder eingesetzt.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

# Domänen, die als Quelle taugen (lesen, nie schalten)
KATALOG_DOMAENEN: tuple[str, ...] = (
    "binary_sensor",
    "sensor",
    "device_tracker",
    "person",
    "input_boolean",
    "input_select",
    "event",
    "lock",
    "cover",
    "media_player",
    "alarm_control_panel",
    # ab 0.8.1: auch was geschaltet wird, sagt etwas über das Haus (gelesen wird nur der Zustand)
    "light",
    "switch",
    "fan",
    "climate",
    "vacuum",
    "assist_satellite",
    "sun",
    "zone",
    "timer",
    "schedule",
    "calendar",
    "number",
    "input_number",
    "select",
    "valve",
    "humidifier",
    "remote",
    "lawn_mower",
    "water_heater",
    "weather",
)
# Attribute, die für Regeln nützlich sind (z. B. Zahl der Figuren im Raum)
NUETZLICHE_ATTRIBUTE: tuple[str, ...] = (
    "personen",
    "device_class",
    "unit_of_measurement",
    "von_id",
    "nach_id",
    "brightness",
    "current_temperature",
    "temperature",
    "hvac_action",
    "current_position",
    "media_content_type",
    "battery_level",
)
MAX_KATALOG: int = 2000
_PLATZHALTER = re.compile(r"^q\d{3,4}$")


@dataclass
class Quelle:
    """Eine Entität im Katalog."""

    entity_id: str
    name: str
    bereich: str | None
    domaene: str
    geraeteklasse: str | None = None
    einheit: str | None = None
    zustaende: list[str] = field(default_factory=list)  # bekannte Zustände (Auswahl)
    attribute: list[str] = field(default_factory=list)
    im_regelwerk: bool = False
    plattform: str | None = None  # Integration, von der die Entität kommt
    zustand: str | None = None  # Zustand im Augenblick

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "name": self.name,
            "bereich": self.bereich,
            "domaene": self.domaene,
            "geraeteklasse": self.geraeteklasse,
            "einheit": self.einheit,
            "zustaende": self.zustaende,
            "attribute": self.attribute,
            "im_regelwerk": self.im_regelwerk,
            "plattform": self.plattform,
            "zustand": self.zustand,
        }


def baue_katalog(
    eintraege: list[dict[str, Any]], im_regelwerk: set[str], domaenen: tuple[str, ...] = KATALOG_DOMAENEN
) -> list[Quelle]:
    """Aus einfachen Einträgen (entity_id, name, bereich, zustand, plattform, attributes) den Katalog bauen.

    Einträge mit „nebensache“ (Diagnose- und Einstell-Entitäten, Verstecktes) bleiben weg, außer
    das Regelwerk nutzt sie schon. Was das Regelwerk nutzt, steht vorn und fällt nie der Obergrenze
    zum Opfer.
    """
    katalog: list[Quelle] = []
    for e in sorted(eintraege, key=lambda x: (x["entity_id"] not in im_regelwerk, x["entity_id"])):
        domaene = e["entity_id"].split(".", 1)[0]
        if domaene not in domaenen:
            continue
        if e.get("nebensache") and e["entity_id"] not in im_regelwerk:
            continue
        attrs: dict[str, Any] = e.get("attributes") or {}
        zustaende = [str(z) for z in attrs.get("options", [])][:20] if "options" in attrs else []
        if not zustaende and domaene in ("binary_sensor", "input_boolean"):
            zustaende = ["on", "off"]
        katalog.append(
            Quelle(
                entity_id=e["entity_id"],
                name=str(e.get("name") or attrs.get("friendly_name") or e["entity_id"]),
                bereich=e.get("bereich"),
                domaene=domaene,
                geraeteklasse=attrs.get("device_class"),
                einheit=attrs.get("unit_of_measurement"),
                zustaende=zustaende,
                attribute=[a for a in NUETZLICHE_ATTRIBUTE if a in attrs and a not in ("device_class",)],
                im_regelwerk=e["entity_id"] in im_regelwerk,
                plattform=e.get("plattform"),
                zustand=e.get("zustand"),
            )
        )
        if len(katalog) >= MAX_KATALOG:
            break
    return katalog


def anonymisiere(katalog: list[Quelle]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Katalog für die KI: Platzhalter statt Kennung und Name.

    Gibt (Katalog für die KI, Zuordnung Platzhalter → entity_id) zurück. Der
    Name wird durch Bereich und Geräteklasse ersetzt, damit keine Personen-
    oder Gerätenamen nach außen gehen.
    """
    aus: list[dict[str, Any]] = []
    zuordnung: dict[str, str] = {}
    bereiche: dict[str, str] = {}  # auch der Bereich kann einen Namen tragen („Zimmer von …“)
    for i, q in enumerate(katalog, start=1):
        platz = f"q{i:03d}"
        zuordnung[platz] = q.entity_id
        bereich = bereiche.setdefault(q.bereich, f"r{len(bereiche) + 1:02d}") if q.bereich else None
        beschreibung = " ".join(x for x in (q.domaene, q.geraeteklasse or "", bereich or "") if x)
        aus.append(
            {
                "quelle": platz,
                "art": beschreibung,
                "bereich": bereich,
                "domaene": q.domaene,
                "geraeteklasse": q.geraeteklasse,
                "einheit": q.einheit,
                "zustaende": q.zustaende,
                "attribute": q.attribute,
                "im_regelwerk": q.im_regelwerk,
            }
        )
    return aus, zuordnung


def setze_quellen_ein(daten: Any, zuordnung: dict[str, str]) -> tuple[Any, list[str]]:
    """In einer KI-Antwort die Platzhalter wieder durch echte Kennungen ersetzen.

    Gibt (Daten, unbekannte Platzhalter) zurück. Unbekannte Platzhalter bleiben
    stehen und fallen danach bei `validate()` als „keine Entität“ auf.
    """
    unbekannt: list[str] = []

    def ersetze(x: Any) -> Any:
        if isinstance(x, dict):
            return {k: ersetze(v) for k, v in x.items()}
        if isinstance(x, list):
            return [ersetze(v) for v in x]
        if isinstance(x, str) and _PLATZHALTER.match(x):
            if x in zuordnung:
                return zuordnung[x]
            unbekannt.append(x)
        return x

    return ersetze(daten), unbekannt


def verstecke_quellen(daten: Any, zuordnung: dict[str, str]) -> Any:
    """Gegenstück zu `setze_quellen_ein`: echte Kennungen durch Platzhalter ersetzen.

    Für ein bestehendes Regelwerk, das zur Verbesserung an die KI geht.
    Kennungen, die nicht im Katalog stehen, werden zu „q_unbekannt“.
    """
    rueck = {v: k for k, v in zuordnung.items()}

    def ersetze(x: Any) -> Any:
        if isinstance(x, dict):
            return {k: ersetze(v) for k, v in x.items()}
        if isinstance(x, list):
            return [ersetze(v) for v in x]
        if isinstance(x, str) and "." in x and x.split(".", 1)[0] in KATALOG_DOMAENEN:
            return rueck.get(x, "q_unbekannt")
        return x

    return ersetze(daten)
