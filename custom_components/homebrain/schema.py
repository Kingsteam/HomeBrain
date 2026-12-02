"""Beschreibung des Regelwerk-Formats als JSON Schema.

Damit kann ein KI-Dienst ein Regelwerk (oder einen Teil davon) in genau dem
Format liefern, das HomeBrain versteht. Das Schema wird aus denselben
Konstanten gebaut, die auch `Regelwerk.validate()` nutzt; die Prüfung beim
Speichern bleibt trotzdem `validate()` (das Schema ist die Bauanleitung, nicht
die Kontrolle).
"""

from __future__ import annotations

from typing import Any

from .const import (
    BEDINGUNGEN,
    MERKMAL_ARTEN,
    MINDESTDAUER_MAX_S,
    NACHWIRKUNG_MAX_S,
    ORT_ARTEN,
    ORT_GEWICHTE,
    ORT_GEWICHTE_GRENZEN,
    PUNKTE_MAX,
    PUNKTE_MIN,
    SEIT_MINDESTENS_MAX_S,
)

SCHEMA_ID = "homebrain-regelwerk/3"

_KENNUNG = {"type": "string", "pattern": "^[a-z0-9][a-z0-9_]{0,48}[a-z0-9]$"}
_ENTITAET = {
    "type": "string",
    "pattern": "^[a-z_]+\\.[a-z0-9_]+$",
    "description": "Quelle: Entität, „merkmal.<id>“ (Ja/Nein) oder „schluss.<frage|ortsfrage>“ "
    "(Wahrscheinlichkeit; bei Ortsfragen Raum als Wert der Bedingung)",
}
_GRUPPE = {
    "type": ["string", "null"],
    "description": "Hinweise einer Gruppe messen dasselbe: nur der stärkste zählt",
}
_PUNKTE = {"type": "number", "minimum": PUNKTE_MIN, "maximum": PUNKTE_MAX}


def _txt(beschreibung: str, **schema: Any) -> dict[str, Any]:
    return {**schema, "description": beschreibung}


def _bedingung() -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["art"],
        "additionalProperties": False,
        "properties": {
            "art": _txt(
                "zustand_ist / zustand_nicht: Text vergleichen; zahl_ueber / zahl_unter: Zahl vergleichen",
                enum=list(BEDINGUNGEN),
            ),
            "wert": _txt("Vergleichswert (Text oder Zahl)"),
            "seit_mindestens_s": _txt(
                "zählt erst, wenn es so lange gilt", type="number", minimum=0, maximum=SEIT_MINDESTENS_MAX_S
            ),
            "attribut": _txt("statt des Zustands dieses Attribut der Quelle prüfen", type=["string", "null"]),
        },
    }


def _bedingt(mit_punkten: bool) -> dict[str, Any]:
    props: dict[str, Any] = {
        "name": _txt("Klartext für den Grund", type="string"),
        "quelle": _ENTITAET,
        "bedingung": _bedingung(),
    }
    if mit_punkten:
        props["punkte"] = _txt(
            "ohne: trifft zu → sicher weg; mit: Punkte für „weg“ (negativ = spricht für daheim)",
            type=["number", "null"],
            minimum=PUNKTE_MIN,
            maximum=PUNKTE_MAX,
        )
    return {
        "type": "object",
        "required": ["quelle"],
        "additionalProperties": False,
        "properties": props,
    }


def regelwerk_schema() -> dict[str, Any]:
    """JSON Schema des ganzen Regelwerks (Draft 2020-12)."""
    gewichte = {
        k: {"type": "number", "minimum": lo, "maximum": hi, "default": ORT_GEWICHTE[k]}
        for k, (lo, hi) in ORT_GEWICHTE_GRENZEN.items()
    }
    frage = {
        "type": "object",
        "required": ["id", "name"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "beschreibung": {"type": "string"},
            "bereich": _txt("Bereich (area_id) oder null = ganzes Haus", type=["string", "null"]),
            "startwert": _txt("Punkte ohne Hinweis (0 = 50:50, negativ = eher nein)", **_PUNKTE),
            "kippen_ja": _txt("ab dieser Wahrscheinlichkeit in % springt Nein auf Ja", type="number"),
            "kippen_nein": _txt("unter dieser Wahrscheinlichkeit in % springt Ja auf Nein", type="number"),
            "mindestdauer_s": {"type": "number", "minimum": 0, "maximum": MINDESTDAUER_MAX_S},
            "vorgabe_ohne_daten": _txt("Antwort, wenn zu wenige Quellen verfügbar sind", type="boolean"),
            "mindest_hinweise": {"type": "integer", "minimum": 0},
            "aktiv": {"type": "boolean"},
        },
    }
    hinweis = {
        "type": "object",
        "required": ["id", "frage", "quelle", "punkte"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "frage": _txt("Kennung der Frage", type="string"),
            "name": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "punkte": _txt(
                "Kantengewicht, wenn die Quelle zutrifft: positiv spricht für Ja, negativ für Nein. "
                "Bei einem Schluss anteilig nach dessen Deutlichkeit",
                **_PUNKTE,
            ),
            "punkte_nein": _txt("Kantengewicht, wenn die Quelle nicht zutrifft (Vorgabe 0)", **_PUNKTE),
            "gruppe": _GRUPPE,
            "aktiv": {"type": "boolean"},
            "lernbar": {"type": "boolean"},
            "herkunft": _txt("wer den Hinweis vorgeschlagen hat (z. B. „von Hand“, „KI“)", type="string"),
        },
    }
    raum = {
        "type": "object",
        "required": ["id", "name", "belegt"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "belegt": _ENTITAET,
            "nachbarn": {"type": "array", "items": {"type": "string"}},
            "belegt_wert": _txt("Zustand, der „belegt“ heißt", type="string", default="on"),
            "personen_attribut": _txt(
                "Attribut der Belegt-Quelle mit der Zahl der Figuren („“ = keins)", type="string"
            ),
        },
    }
    ortsfrage = {
        "type": "object",
        "required": ["id", "name"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "art": {"enum": list(ORT_ARTEN)},
            "beschreibung": {"type": "string"},
            "weg": {"type": "array", "items": _bedingt(mit_punkten=True)},
            "ausschluss": _txt(
                "frühere Ortsfragen: dort ist schon jemand", type="array", items={"type": "string"}
            ),
            "ausschluss_ausser": {"type": "array", "items": _bedingt(mit_punkten=False)},
            "halbwertszeit_s": {"type": "number", "minimum": 60, "maximum": SEIT_MINDESTENS_MAX_S},
            "mindestdauer_s": {"type": "number", "minimum": 0, "maximum": MINDESTDAUER_MAX_S},
            "aktiv": {"type": "boolean"},
            "gewichte": {"type": "object", "additionalProperties": False, "properties": gewichte},
        },
    }
    orthinweis = {
        "type": "object",
        "required": ["id", "ortsfrage", "raum", "quelle", "punkte"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "ortsfrage": {"type": "string"},
            "raum": {"type": "string"},
            "name": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "punkte": _txt("Gewicht für diesen Raum", **_PUNKTE),
            "aktiv": {"type": "boolean"},
            "herkunft": {"type": "string"},
            "auch": _txt("zählt nur, wenn alle zutreffen", type="array", items=_bedingt(mit_punkten=False)),
            "gruppe": _GRUPPE,
        },
    }
    zeit = {"type": "number", "minimum": 0, "maximum": NACHWIRKUNG_MAX_S}
    merkmal = {
        "type": "object",
        "required": ["id", "name"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "art": _txt(
                "bedingung: Quelle+Bedingung (mit nachwirkung_s); mindestens: anzahl der teile "
                "innerhalb_s; zaehler: Bedingung anzahl Mal wahr innerhalb_s",
                enum=list(MERKMAL_ARTEN),
            ),
            "beschreibung": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "teile": _txt("nur bei mindestens", type="array", items=_bedingt(mit_punkten=False)),
            "anzahl": {"type": "integer", "minimum": 1},
            "innerhalb_s": _txt("Zeitfenster in Sekunden", **zeit),
            "nachwirkung_s": _txt("bleibt so lange wahr, nachdem die Bedingung endete", **zeit),
            "aktiv": {"type": "boolean"},
            "herkunft": {"type": "string"},
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_ID,
        "title": "HomeBrain-Regelwerk",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "version": {"type": "integer"},
            "fragen": {"type": "array", "items": frage},
            "hinweise": {"type": "array", "items": hinweis},
            "raeume": {"type": "array", "items": raum},
            "ortsfragen": {"type": "array", "items": ortsfrage},
            "orthinweise": {"type": "array", "items": orthinweis},
            "merkmale": _txt("Zwischensignale des Schlussnetzes", type="array", items=merkmal),
            "raumwechsel": _txt(
                "Ereignis-Quellen mit Attributen von_id/nach_id", type="array", items=_ENTITAET
            ),
            "geaendert_von": {"type": "string"},
            "grund": {"type": "string"},
        },
    }
