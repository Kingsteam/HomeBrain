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
    MAX_LOSLASSEN,
    MAX_NUR_WENN,
    MAX_URSACHEN,
    MAX_WERTE,
    MERKMAL_ARTEN,
    MINDESTDAUER_MAX_S,
    NACHWIRKUNG_MAX_S,
    ORT_ARTEN,
    ORT_GEWICHTE,
    ORT_GEWICHTE_GRENZEN,
    PUNKTE_MAX,
    PUNKTE_MIN,
    SEIT_MINDESTENS_MAX_S,
    TAGTYPEN,
    VERFALL_MAX_S,
)

SCHEMA_ID = "homebrain-regelwerk/4"

_KENNUNG = {"type": "string", "pattern": "^[a-z0-9][a-z0-9_]{0,48}[a-z0-9]$"}
_ENTITAET = {
    "type": "string",
    "pattern": "^[a-z_]+\\.[a-z0-9_]+$",
    "description": "Quelle: Entität, „merkmal.<id>“ (Ja/Nein) oder „schluss.<frage|ortsfrage|zustand>“ "
    "(Wahrscheinlichkeit; bei Ortsfragen und Zustandsknoten der Raum bzw. Wert als Wert der Bedingung, "
    "bei Zustandsknoten mit „attribut“ = Kennung einer verborgenen Ursache deren Wahrscheinlichkeit)",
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
            "veraltet_nach_s": _txt(
                "hat die Quelle so lange nichts gemeldet, zählt sie als „weiß nicht“ (0 = nie)",
                type="number",
                minimum=0,
                maximum=SEIT_MINDESTENS_MAX_S,
            ),
            "unschaerfe": _txt(
                "nur zahl_ueber / zahl_unter: weicher Übergang um den Grenzwert. Bei Grenze 20 und "
                "Unschärfe 2 zählt 18 gar nicht, 20 halb, 22 voll (0 = harter Vergleich)",
                type="number",
                minimum=0,
            ),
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
            "mindestdauer_ja_s": {"type": ["number", "null"], "minimum": 0, "maximum": MINDESTDAUER_MAX_S},
            "vorgabe_ohne_daten": _txt("Antwort, wenn zu wenige Quellen verfügbar sind", type="boolean"),
            "mindest_hinweise": {"type": "integer", "minimum": 0},
            "aktiv": {"type": "boolean"},
            "kosten_falsch_ja": _txt(
                "wie schlimm ein falsches Ja ist (mit kosten_falsch_nein > 0 ersetzt das die Kipp-Grenzen)",
                type="number",
                minimum=0,
            ),
            "kosten_falsch_nein": _txt("wie schlimm ein falsches Nein ist", type="number", minimum=0),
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
            "nur_wenn": _txt(
                "Voraussetzung: Die Kante zählt nur, soweit alle diese Quellen zutreffen (anteilig nach "
                "ihrer Wahrscheinlichkeit; bei einer Frage zählt die angezeigte Wahrscheinlichkeit). "
                "Trifft die Voraussetzung nicht zu, ruht die Kante: Sie gibt keine Punkte und zählt "
                "nicht als verfügbare Quelle. Für „wenn A nicht gilt“: zustand_ist off",
                type="array",
                maxItems=MAX_NUR_WENN,
                items=_bedingt(mit_punkten=False),
            ),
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
                "innerhalb_s; zaehler: Bedingung anzahl Mal wahr innerhalb_s; folge: die teile treten "
                "der Reihe nach ein (Muster); uhrzeit: zwischen von und bis",
                enum=list(MERKMAL_ARTEN),
            ),
            "beschreibung": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "teile": _txt(
                "bei mindestens: die Teile; bei folge: die Schritte in ihrer Reihenfolge",
                type="array",
                items=_bedingt(mit_punkten=False),
            ),
            "ohne": _txt(
                "nur folge: trifft eines davon zu, beginnt der Ablauf von vorn",
                type="array",
                items=_bedingt(mit_punkten=False),
            ),
            "streng": _txt(
                "nur folge: jeder Schritt muss nach dem vorigen neu wahr werden (sonst reicht „ist wahr“)",
                type="boolean",
            ),
            "von": _txt("nur uhrzeit: Beginn „HH:MM“ (Ortszeit)", type="string"),
            "bis": _txt("nur uhrzeit: Ende „HH:MM“; kleiner als von = über Mitternacht", type="string"),
            "tage": _txt(
                "nur uhrzeit: Wochentage 0 = Montag … 6 = Sonntag (leer = alle)",
                type="array",
                items={"type": "integer", "minimum": 0, "maximum": 6},
            ),
            "anzahl": {"type": "integer", "minimum": 1},
            "innerhalb_s": _txt("Zeitfenster in Sekunden", **zeit),
            "nachwirkung_s": _txt("bleibt so lange wahr, nachdem die Bedingung endete", **zeit),
            "aktiv": {"type": "boolean"},
            "herkunft": {"type": "string"},
        },
    }
    anteil = {"type": "number", "minimum": 0, "maximum": 1}
    tor = {
        "type": "object",
        "required": ["von", "nach", "quelle"],
        "additionalProperties": False,
        "properties": {
            "von": {"type": "string"},
            "nach": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "name": {"type": "string"},
            "faktor_zu": _txt(
                "Stärke des Wegs bei geschlossenem Tor (0 = gesperrt)", type="number", minimum=0
            ),
            "faktor_offen": _txt("Stärke des Wegs bei offenem Tor", type="number", minimum=0),
        },
    }
    beobachtung = {
        "type": "object",
        "required": ["id", "quelle", "wert"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "wert": _txt("für diesen Wert des Knotens spricht die Beobachtung", type="string"),
            "trifft": _txt("wie oft die Quelle zutrifft, wenn der Wert stimmt", **anteil),
            "sonst": _txt("wie oft sie zutrifft, wenn ein anderer Wert stimmt", **anteil),
            "ursache": _txt(
                "Kennung einer verborgenen Ursache: nur wenn sie zutrifft, sagt die Quelle etwas",
                type=["string", "null"],
            ),
            "aktiv": {"type": "boolean"},
        },
    }
    loslassen = {
        "type": "object",
        "required": ["id", "quelle"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "nach": _txt("Wert danach; leer = weiß nicht (die Erinnerung ist gelöscht)", type="string"),
            "aktiv": {"type": "boolean"},
        },
    }
    ursache = {
        "type": "object",
        "required": ["id", "name"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "anfangs": _txt("Wahrscheinlichkeit zu Beginn", **anteil),
            "wechsel_pro_stunde": _txt("wie oft sie im Schnitt kippt", type="number", minimum=0),
        },
    }
    zustand = {
        "type": "object",
        "required": ["id", "name", "werte"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "werte": _txt(
                "die möglichen Werte, genau einer gilt", type="array", items=_KENNUNG, maxItems=MAX_WERTE
            ),
            "beschreibung": {"type": "string"},
            "verweildauer_s": _txt("so lange bleibt ein Wert im Schnitt", type="number", minimum=1),
            "wege": _txt(
                "Wert → erlaubte nächste Werte (fehlt ein Wert, sind alle erlaubt)",
                type="object",
                additionalProperties={"type": "array", "items": {"type": "string"}},
            ),
            "tore": _txt("Quellen, die einen Weg öffnen oder sperren", type="array", items=tor),
            "beobachtungen": {"type": "array", "items": beobachtung},
            "loslassen": _txt(
                "Auslöser, die die Erinnerung löschen, sobald ihre Bedingung wahr wird",
                type="array",
                items=loslassen,
                maxItems=MAX_LOSLASSEN,
            ),
            "verfall_s": _txt(
                "ohne Bestätigung verblasst die Erinnerung in etwa dieser Zeit zu „weiß nicht“ (0 = nie)",
                type="number",
                minimum=0,
                maximum=VERFALL_MAX_S,
            ),
            "ursachen": _txt(
                "verborgene Ursachen, z. B. „Sender ist am Tier“",
                type="array",
                items=ursache,
                maxItems=MAX_URSACHEN,
            ),
            "takt_s": _txt("eine anhaltende Beobachtung zählt einmal je Takt", type="number", minimum=5),
            "min_wahrscheinlichkeit": anteil,
            "wechsel_abstand": anteil,
            "mindestdauer_s": {"type": "number", "minimum": 0, "maximum": MINDESTDAUER_MAX_S},
            "aktiv": {"type": "boolean"},
        },
    }
    anker = {
        "type": "object",
        "required": ["id", "quelle", "knoten", "wert"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "name": {"type": "string"},
            "quelle": _ENTITAET,
            "bedingung": _bedingung(),
            "knoten": _txt("Frage, Ortsfrage oder Zustandsknoten, dessen Wahrheit feststeht", type="string"),
            "wert": _txt("on/off, Raum, „weg“ oder Wert des Zustandsknotens", type="string"),
            "wirkt": _txt("auch einrechnen (sonst nur als Prüfpunkt festhalten)", type="boolean"),
            "aktiv": {"type": "boolean"},
        },
    }
    gewohnheit = {
        "type": "object",
        "required": ["id", "knoten"],
        "additionalProperties": False,
        "properties": {
            "id": _KENNUNG,
            "knoten": {"type": "string"},
            "wert": _txt("on/off, Raum, „weg“ oder Wert des Zustandsknotens", type="string"),
            "tagtyp": {"enum": list(TAGTYPEN)},
            "stunden": _txt(
                "Wahrscheinlichkeit je Stunde 0–23 (Ortszeit)",
                type="array",
                items=anteil,
                minItems=24,
                maxItems=24,
            ),
            "gewicht": _txt("Kantengewicht der Gewohnheit", **_PUNKTE),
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
            "zustaende": _txt(
                "Zustandsknoten: mehrere Werte mit Wegen, Toren und verborgenen Ursachen",
                type="array",
                items=zustand,
            ),
            "anker": _txt("sichere Momente: hier steht die Wahrheit fest", type="array", items=anker),
            "gewohnheiten": _txt("was um welche Uhrzeit üblich ist", type="array", items=gewohnheit),
            "raumwechsel": _txt(
                "Ereignis-Quellen mit Attributen von_id/nach_id", type="array", items=_ENTITAET
            ),
            "geaendert_von": {"type": "string"},
            "grund": {"type": "string"},
        },
    }
