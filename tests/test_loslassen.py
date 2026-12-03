"""0.10: Zustandsknoten als Gedächtnis, das auch loslassen kann.

Auslöser löschen die Erinnerung (danach „weiß nicht“ oder ein fester Wert), und
mit `verfall_s` verblasst sie ohne Bestätigung. Alle Geräte simuliert.
"""

from __future__ import annotations

import json
from typing import Any

from custom_components.homebrain.anonym import Schluessel, regelwerk_anonym
from custom_components.homebrain.const import ORT_UNBEKANNT
from custom_components.homebrain.regelwerk import Regelwerk

from .test_schlussnetz import T0, Welt, _lauf, baue, s


def gedaechtnis(**mehr: Any) -> dict[str, Any]:
    """Ein Tier ist da oder fort; Wechsel nur bei offener Tür, ein Liegeplatz bestätigt „da“."""
    knoten = {
        "id": "tier_ort",
        "name": "Tier da oder fort",
        "werte": ["da", "fort"],
        "verweildauer_s": 3600,
        "takt_s": 600,
        "tore": [
            {"von": "da", "nach": "fort", "quelle": "binary_sensor.tuer"},
            {"von": "fort", "nach": "da", "quelle": "binary_sensor.tuer"},
        ],
        "beobachtungen": [
            {
                "id": "platz",
                "name": "Liegeplatz belegt",
                "quelle": "binary_sensor.platz",
                "wert": "da",
                "trifft": 0.95,
                "sonst": 0.05,
            }
        ],
        "loslassen": [
            {"id": "sender_weit", "name": "Sender weit weg", "quelle": "binary_sensor.sender_weit"},
        ],
        "mindestdauer_s": 0,
    }
    knoten.update(mehr)
    return {"version": 1, "zustaende": [knoten]}


def _welt() -> Welt:
    welt = Welt()
    welt.setze("binary_sensor.tuer", "off", T0)
    welt.setze("binary_sensor.platz", "on", T0)
    welt.setze("binary_sensor.sender_weit", "off", T0)
    return welt


def _gemerkt(netz, welt) -> None:
    """Platz belegt, dann schweigt er (unbekannt): das Gedächtnis hält „da“."""
    _lauf(netz, welt, 60, 1200, 60)
    welt.setze("binary_sensor.platz", "unknown", s(1260))
    _lauf(netz, welt, 1260, 1260 + 4 * 3600, 300)


def test_gedaechtnis_haelt_ohne_ausloeser():
    welt = _welt()
    netz = baue(gedaechtnis(), welt)
    _gemerkt(netz, welt)
    assert netz.zustaende["tier_ort"].antwort == "da"


def test_ausloeser_laesst_los_und_neue_beobachtung_merkt_wieder():
    welt = _welt()
    netz = baue(gedaechtnis(), welt)
    _gemerkt(netz, welt)
    t = 1260 + 4 * 3600 + 60
    welt.setze("binary_sensor.sender_weit", "on", s(t))
    netz.rechne_alles(s(t))
    stand = netz.zustaende["tier_ort"]
    assert stand.antwort == ORT_UNBEKANNT
    assert abs(stand.filter.anteile()["da"] - 0.5) < 0.01
    assert stand.attribute()["grund"].startswith("Losgelassen: Sender weit weg")
    # Der Auslöser bleibt an: Er löscht nicht immer wieder, der Platz merkt sich „da“ neu.
    welt.setze("binary_sensor.platz", "on", s(t + 120))
    _lauf(netz, welt, t + 120, t + 1800, 60)
    assert stand.antwort == "da"


def test_ausloeser_mit_zielwert():
    daten = gedaechtnis()
    daten["zustaende"][0]["loslassen"][0]["nach"] = "fort"
    welt = _welt()
    netz = baue(daten, welt)
    _gemerkt(netz, welt)
    t = 1260 + 4 * 3600 + 60
    welt.setze("binary_sensor.sender_weit", "on", s(t))
    _lauf(netz, welt, t, t + 600, 60)
    assert netz.zustaende["tier_ort"].antwort == "fort"


def test_ausloeser_beim_start_schadet_nicht():
    welt = _welt()
    welt.setze("binary_sensor.sender_weit", "on", T0)
    netz = baue(gedaechtnis(), welt)
    _lauf(netz, welt, 60, 1200, 60)
    assert netz.zustaende["tier_ort"].antwort == "da"


def test_verfall_laesst_die_erinnerung_verblassen():
    welt = _welt()
    ohne = baue(gedaechtnis(), welt)
    mit = baue(gedaechtnis(verfall_s=3600), welt)
    for netz in (ohne, mit):
        _gemerkt(netz, welt)
    assert ohne.zustaende["tier_ort"].antwort == "da"
    assert mit.zustaende["tier_ort"].antwort == ORT_UNBEKANNT
    assert abs(mit.zustaende["tier_ort"].filter.anteile()["da"] - 0.5) < 0.05


def test_verfall_wird_durch_bestaetigung_aufgehalten():
    welt = _welt()
    netz = baue(gedaechtnis(verfall_s=3600), welt)
    _lauf(netz, welt, 60, 4 * 3600, 300)  # Platz bleibt belegt
    assert netz.zustaende["tier_ort"].antwort == "da"


def test_loslassen_pruefung():
    daten = gedaechtnis(verfall_s=10)
    daten["zustaende"][0]["loslassen"] += [
        {"id": "platz", "quelle": "binary_sensor.x"},  # gleiche Kennung wie eine Beobachtung
        {"id": "falsch", "quelle": "binary_sensor.y", "nach": "garten"},
    ]
    fehler = " ".join(Regelwerk.from_dict(daten).validate())
    assert "Loslassen 'platz': Kennung ungültig oder doppelt" in fehler
    assert "Wert 'garten' gibt es nicht" in fehler
    assert "verfall_s" in fehler


def test_loslassen_quellen_und_rundreise():
    rw = Regelwerk.from_dict(gedaechtnis(verfall_s=7200))
    assert "binary_sensor.sender_weit" in rw.quellen()
    assert Regelwerk.from_dict(rw.to_dict()).to_dict() == rw.to_dict()


def test_loslassen_geht_umgeschluesselt_an_die_ki():
    aus = regelwerk_anonym(Schluessel(), Regelwerk.from_dict(gedaechtnis()).to_dict())
    z = aus["zustaende"][0]
    assert "loslassen" in z and "nach" in z["loslassen"][0]
    text = json.dumps(aus)
    assert "sender_weit" not in text and "binary_sensor" not in text
