"""Änderungen am Regelwerk in einem Satz beschreiben, für Menschen.

Ohne Home Assistant. Unter jedem Vorschlag der KI steht so nicht nur „neu hinweis h93“, sondern
was die Kante tut: „Personen Küche über 2 → Gäste im Haus: +3 Punkte, nur wenn Zorica da unter 40 %“.
Namen von Entitäten kommen von außen (`namen`), sonst steht die Entität selbst da.
"""

from __future__ import annotations

from typing import Any

from . import aenderungen as ae

_KNOTEN = (("fragen", "Frage"), ("ortsfragen", "Ort"), ("zustaende", "Gedächtnis"), ("merkmale", "Merkmal"))
_ART_NAME = {
    "frage": "Frage",
    "ortsfrage": "Ort",
    "zustand": "Gedächtnis",
    "merkmal": "Merkmal",
    "raum": "Raum",
    "anker": "Sicherer Moment",
    "gewohnheit": "Gewohnheit",
}
# Felder, die beim Ändern genannt werden (der Rest ist für Menschen ohne Belang)
_FELDER = {
    "punkte": "Punkte",
    "punkte_nein": "Punkte sonst",
    "gruppe": "Gruppe",
    "aktiv": "aktiv",
    "startwert": "Startwert",
    "mindestdauer_s": "Mindestdauer (s)",
    "mindestdauer_ja_s": "Mindestdauer für Ja (s)",
    "kippen_ja": "Ja ab %",
    "kippen_nein": "Nein unter %",
    "name": "Name",
    "raum": "Raum",
}


def _zahl(x: Any) -> str:
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return str(x)


def _wert(x: Any) -> str:
    return "–" if x in (None, "") else _zahl(x)


def _namen_im_netz(regelwerk: dict[str, Any]) -> dict[str, str]:
    aus: dict[str, str] = {}
    for liste, _art in _KNOTEN:
        for e in regelwerk.get(liste) or []:
            if isinstance(e, dict) and e.get("id"):
                aus[str(e["id"])] = str(e.get("name") or e["id"])
    return aus


def _quelle(q: str, netz: dict[str, str], namen: dict[str, str]) -> str:
    art, _, rest = q.partition(".")
    if art in ("schluss", "merkmal"):
        return f"„{netz.get(rest, rest)}“"
    return f"„{namen[q]}“" if q in namen else q


def _bedingung(b: dict[str, Any] | None, prozent: bool) -> str:
    b = b or {}
    art, wert = b.get("art", "zustand_ist"), b.get("wert", "on")
    if art == "zustand_ist":
        text = "an" if str(wert) == "on" else "aus" if str(wert) == "off" else f"= {wert}"
    elif art == "zustand_nicht":
        text = "nicht an" if str(wert) == "on" else "nicht aus" if str(wert) == "off" else f"≠ {wert}"
    elif art == "zahl_ueber":
        text = f"über {_zahl(wert)}{' %' if prozent else ''}"
    elif art == "zahl_unter":
        text = f"unter {_zahl(wert)}{' %' if prozent else ''}"
    else:
        text = f"{art} {wert}"
    if b.get("attribut"):
        text = f"({b['attribut']}) {text}"
    if float(b.get("seit_mindestens_s") or 0) > 0:
        text += f" seit {_zahl(b['seit_mindestens_s'])} s"
    return text


def _wenn(q: str, b: dict[str, Any] | None, netz: dict[str, str], namen: dict[str, str]) -> str:
    return f"{_quelle(q, netz, namen)} {_bedingung(b, q.startswith('schluss.'))}"


def _kante(art: str, e: dict[str, Any], netz: dict[str, str], namen: dict[str, str]) -> str:
    quelle = str(e.get("quelle") or "")
    vorne = _wenn(quelle, e.get("bedingung"), netz, namen)
    if art == "hinweis":
        ziel = f"„{netz.get(str(e.get('frage')), e.get('frage'))}“"
        extra = e.get("nur_wenn") or []
    else:
        ziel = f"„{netz.get(str(e.get('ortsfrage')), e.get('ortsfrage'))}“ ist {e.get('raum')}"
        extra = e.get("auch") or []
    text = f"{vorne} → {ziel}: {float(e.get('punkte') or 0):+g} Punkte"
    if float(e.get("punkte_nein") or 0):
        text += f" (sonst {float(e['punkte_nein']):+g})"
    bedingt = [
        _wenn(str(v.get("quelle")), v.get("bedingung"), netz, namen) for v in extra if isinstance(v, dict)
    ]
    if bedingt:
        text += ", nur wenn " + " und ".join(bedingt)
    if e.get("gruppe"):
        text += f", Gruppe {e['gruppe']} (zählt nur die stärkste)"
    return text


def beschreibe(
    art: str, eintrag: dict[str, Any], regelwerk: dict[str, Any], namen: dict[str, str] | None = None
) -> str:
    """Ein Eintrag in einem Satz."""
    netz, namen = _namen_im_netz(regelwerk), namen or {}
    if art in ("hinweis", "orthinweis"):
        return _kante(art, eintrag, netz, namen)
    text = f"{_ART_NAME.get(art, art)} „{eintrag.get('name') or eintrag.get('id')}“"
    if art == "merkmal" and eintrag.get("quelle"):
        text += f": {_wenn(str(eintrag['quelle']), eintrag.get('bedingung'), netz, namen)}"
    elif eintrag.get("beschreibung"):
        text += f": {eintrag['beschreibung']}"
    return text


def unterschied(alt: dict[str, Any], neu: dict[str, Any]) -> str:
    """Was sich an einem Eintrag geändert hat, nur die Felder, die Menschen etwas sagen."""
    teile = []
    for feld, name in _FELDER.items():
        a, n = alt.get(feld), neu.get(feld)
        if a != n and not (a in (None, "", 0, 0.0) and n in (None, "", 0, 0.0)):
            teile.append(f"{name} {_wert(a)} → {_wert(n)}")
    for feld, name in (
        ("bedingung", "Bedingung"),
        ("quelle", "Quelle"),
        ("nur_wenn", "Voraussetzung"),
        ("auch", "Zusatz"),
    ):
        if alt.get(feld) != neu.get(feld) and (alt.get(feld) or neu.get(feld)):
            teile.append(f"{name} geändert")
    return ", ".join(teile)


def klartext(
    aenderungen: list[dict[str, Any]],
    vorher: dict[str, Any],
    nachher: dict[str, Any],
    namen: dict[str, str] | None = None,
) -> None:
    """Jeder Änderung ein Feld „text“ geben: was sie im Netz bewirkt."""
    for a in aenderungen:
        art, kennung = a["art"], a["id"]
        try:
            alt = ae.finde(vorher, art, kennung)
            neu = ae.finde(nachher, art, kennung)
        except ae.AenderungFehler:
            continue
        if a["aktion"] == "entfernen" and alt:
            a["text"] = beschreibe(art, alt, vorher, namen)
        elif a["aktion"] == "aendern" and alt and neu:
            was = unterschied(alt, neu)
            a["text"] = beschreibe(art, neu, nachher, namen) + (f" ({was})" if was else "")
        elif neu:
            a["text"] = beschreibe(art, neu, nachher, namen)
