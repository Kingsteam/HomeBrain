"""Prüfung des Regelwerks."""

from __future__ import annotations

from custom_components.homebrain.regelwerk import Regelwerk

from .conftest import beispiel_regelwerk


def test_beispiel_ist_gueltig():
    assert Regelwerk.from_dict(beispiel_regelwerk()).validate() == []


def test_fehler_werden_gefunden():
    d = beispiel_regelwerk()
    d["hinweise"][0]["frage"] = "gibt_es_nicht"
    d["hinweise"][1]["bedingung"] = {"art": "formel_xy", "wert": 1}
    d["hinweise"][2]["punkte"] = 99
    d["fragen"][0]["kippen_ja"] = 30  # kleiner als kippen_nein
    fehler = Regelwerk.from_dict(d).validate()
    assert any("gibt es nicht" in f for f in fehler)
    assert any("unbekannt" in f for f in fehler)
    assert any("punkte" in f for f in fehler)
    assert any("Grenzen" in f for f in fehler)


def test_rundreise():
    rw = Regelwerk.from_dict(beispiel_regelwerk())
    assert Regelwerk.from_dict(rw.to_dict()) == rw
