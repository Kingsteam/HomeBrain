"""Einzelne Änderungen am Regelwerk, mit Verlauf und Rücknahme.

Reine Funktionen ohne Home Assistant. Jede Änderung betrifft genau einen
Eintrag (Frage, Hinweis, Raum, Ortsfrage, Ort-Hinweis) und wird mit
„vorher“ und „nachher“ festgehalten, damit sie sich zurücknehmen lässt.
"""

from __future__ import annotations

import copy
from typing import Any

# Art des Eintrags → Liste im Regelwerk
ARTEN: dict[str, str] = {
    "frage": "fragen",
    "hinweis": "hinweise",
    "raum": "raeume",
    "ortsfrage": "ortsfragen",
    "orthinweis": "orthinweise",
    "merkmal": "merkmale",
    "zustand": "zustaende",
    "anker": "anker",
    "gewohnheit": "gewohnheiten",
}
GANZES = "regelwerk"  # Eintrag im Verlauf für „ganzes Regelwerk ersetzt“


class AenderungFehler(ValueError):
    """Die Änderung passt nicht (unbekannte Art, Kennung fehlt oder doppelt …)."""


def _liste(daten: dict[str, Any], art: str) -> list[dict[str, Any]]:
    if art not in ARTEN:
        raise AenderungFehler(f"Unbekannte Art {art!r} (erlaubt: {', '.join(ARTEN)})")
    return daten.setdefault(ARTEN[art], [])


def _index(liste: list[dict[str, Any]], eintrag_id: str) -> int | None:
    return next((i for i, e in enumerate(liste) if e.get("id") == eintrag_id), None)


def finde(daten: dict[str, Any], art: str, eintrag_id: str) -> dict[str, Any] | None:
    liste = _liste(daten, art)
    i = _index(liste, eintrag_id)
    return copy.deepcopy(liste[i]) if i is not None else None


def aendern(
    daten: dict[str, Any], art: str, eintrag_id: str, felder: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Felder eines Eintrags ändern. Gibt (neues Regelwerk, vorher, nachher) zurück."""
    if "id" in felder and felder["id"] != eintrag_id:
        raise AenderungFehler("Die Kennung (id) lässt sich nicht ändern")
    neu = copy.deepcopy(daten)
    liste = _liste(neu, art)
    i = _index(liste, eintrag_id)
    if i is None:
        raise AenderungFehler(f"{art} {eintrag_id!r} gibt es nicht")
    vorher = copy.deepcopy(liste[i])
    liste[i] = {**liste[i], **copy.deepcopy(felder)}
    return neu, vorher, copy.deepcopy(liste[i])


def hinzufuegen(
    daten: dict[str, Any], art: str, eintrag: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Neuen Eintrag anhängen. Gibt (neues Regelwerk, nachher) zurück."""
    eintrag_id = eintrag.get("id")
    if not eintrag_id:
        raise AenderungFehler("Der neue Eintrag braucht eine Kennung (id)")
    neu = copy.deepcopy(daten)
    liste = _liste(neu, art)
    if _index(liste, eintrag_id) is not None:
        raise AenderungFehler(f"{art} {eintrag_id!r} gibt es schon")
    liste.append(copy.deepcopy(eintrag))
    return neu, copy.deepcopy(eintrag)


def entfernen(daten: dict[str, Any], art: str, eintrag_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Eintrag entfernen. Gibt (neues Regelwerk, vorher) zurück."""
    neu = copy.deepcopy(daten)
    liste = _liste(neu, art)
    i = _index(liste, eintrag_id)
    if i is None:
        raise AenderungFehler(f"{art} {eintrag_id!r} gibt es nicht")
    return neu, liste.pop(i)


def zuruecknehmen(daten: dict[str, Any], eintrag: dict[str, Any]) -> tuple[dict[str, Any], Any, Any]:
    """Eine Verlaufs-Zeile rückgängig machen. Gibt (neues Regelwerk, vorher, nachher) zurück.

    „vorher“/„nachher“ beziehen sich auf die Rücknahme selbst, damit auch sie
    wieder in den Verlauf kommt (und sich zurücknehmen lässt).
    """
    art, eintrag_id = eintrag["art"], eintrag["id"]
    alt, neu_stand = eintrag.get("vorher"), eintrag.get("nachher")
    if art == GANZES:
        if not isinstance(alt, dict):
            raise AenderungFehler("Für diese Zeile ist kein früheres Regelwerk gespeichert")
        return copy.deepcopy(alt), None, None
    if alt is None:  # war ein Hinzufügen → wieder entfernen
        neu, vorher = entfernen(daten, art, eintrag_id)
        return neu, vorher, None
    if neu_stand is None:  # war ein Entfernen → wieder hinzufügen
        neu, nachher = hinzufuegen(daten, art, alt)
        return neu, None, nachher
    neu = copy.deepcopy(daten)  # war ein Ändern → alten Stand zurück
    liste = _liste(neu, art)
    i = _index(liste, eintrag_id)
    if i is None:
        raise AenderungFehler(f"{art} {eintrag_id!r} gibt es nicht mehr")
    vorher = copy.deepcopy(liste[i])
    liste[i] = copy.deepcopy(alt)
    return neu, vorher, copy.deepcopy(alt)
