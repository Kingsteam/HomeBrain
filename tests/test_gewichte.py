"""0.4: Gewichte im Regelwerk, gewogenes „weg“, Attribut-Bedingung, Schema, Katalog.

Alle Geräte simuliert, keine Hausdaten.
"""

from __future__ import annotations

from dataclasses import fields
from datetime import UTC, datetime

from custom_components.homebrain.const import ORT_GEWICHTE, ORT_GEWICHTE_GRENZEN, ORT_UNBEKANNT, ORT_WEG
from custom_components.homebrain.katalog import (
    anonymisiere,
    baue_katalog,
    setze_quellen_ein,
    verstecke_quellen,
)
from custom_components.homebrain.ort import Gedaechtnis, OrtBeitrag, RaumLage, rechne_ort
from custom_components.homebrain.regelwerk import (
    Anker,
    Bedingt,
    Bedingung,
    Beobachtung,
    Frage,
    Gewichte,
    Gewohnheit,
    Hinweis,
    Merkmal,
    OrtHinweis,
    Ortsfrage,
    Raum,
    Regelwerk,
    Tor,
    Ursache,
    Zustand,
)
from custom_components.homebrain.schema import regelwerk_schema

from .conftest import beispiel_regelwerk
from .test_ort_ha import TIER, _setze, regelwerk_mit_orten

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def lage(**belegt: bool | None) -> list[RaumLage]:
    return [RaumLage(r, r.upper(), b) for r, b in belegt.items()]


# --- reine Rechnung ---------------------------------------------------------


def test_ohne_gewichte_gelten_die_vorgaben():
    g = Gewichte.from_dict(None)
    for k, v in ORT_GEWICHTE.items():
        assert getattr(g, k) == v


def test_gewichte_aus_dem_regelwerk_wirken():
    # Belegt zählt hier gar nichts: ohne andere Hinweise bleibt es unbekannt.
    e = rechne_ort(
        lage(a=True, b=False), {}, Gedaechtnis(), T0, 1800, gewichte=Gewichte(belegt=0.0, frei=0.0)
    )
    assert e.ziel == ORT_UNBEKANNT


def test_gewogenes_weg_gewinnt_ohne_gegenbeweis():
    weg = [OrtBeitrag("Tracker nicht daheim", 3.0)]
    e = rechne_ort(lage(a=False, b=False), {}, Gedaechtnis(), T0, 1800, weg=weg, weg_bekannt=True)
    assert e.ziel == ORT_WEG
    assert e.sicherheit(ORT_WEG) > 0.5
    assert "Tracker nicht daheim" in e.grund(ORT_WEG, {})


def test_gewogenes_weg_verliert_gegen_raum_mit_beweis():
    """Halsband vergessen: Tracker sagt weg, aber Raum belegt und zweite Figur gesehen."""
    weg = [OrtBeitrag("Tracker nicht daheim", 3.0)]
    hinweise = {"a": [OrtBeitrag("zweite Figur im Raum", 2.5)]}
    e = rechne_ort(lage(a=True, b=False), hinweise, Gedaechtnis(), T0, 1800, weg=weg, weg_bekannt=True)
    assert e.ziel == "a"


def test_negativer_weg_hinweis_spricht_fuer_daheim():
    weg = [OrtBeitrag("Tracker nicht daheim", 3.0), OrtBeitrag("Kamera sieht Tier", -4.0)]
    e = rechne_ort(lage(a=False, b=False), {}, Gedaechtnis(), T0, 1800, weg=weg, weg_bekannt=True)
    assert e.ziel != ORT_WEG


def test_hartes_weg_bleibt_hart():
    hinweise = {"a": [OrtBeitrag("Kamera", 9.0)]}
    e = rechne_ort(lage(a=True), hinweise, Gedaechtnis(), T0, 1800, weg_grund="Spaziergang")
    assert e.ziel == ORT_WEG
    assert e.sicherheit(ORT_WEG) == 0.9


def test_ohne_gewogene_weg_hinweise_kein_kandidat_weg():
    e = rechne_ort(lage(a=False), {}, Gedaechtnis(), T0, 1800)
    assert ORT_WEG not in e.wahrscheinlichkeiten


# --- Regelwerk ----------------------------------------------------------------


def _ort_rw(**gewichte) -> Regelwerk:
    return Regelwerk.from_dict(
        {
            "raeume": [{"id": "raum_a", "name": "A", "belegt": "binary_sensor.a"}],
            "ortsfragen": [
                {
                    "id": "tier_raum",
                    "name": "Tier",
                    "art": "tier",
                    "gewichte": gewichte,
                    "weg": [
                        {
                            "name": "Tracker weg",
                            "quelle": "device_tracker.t",
                            "bedingung": {"art": "zustand_nicht", "wert": "home"},
                            "punkte": 3,
                        }
                    ],
                }
            ],
        }
    )


def test_gewichte_werden_geprueft():
    assert _ort_rw(belegt=3.0).validate() == []
    fehler = _ort_rw(ausschluss=2.0, min_wahrscheinlichkeit=1.5).validate()
    assert any("gewichte.ausschluss" in f for f in fehler)
    assert any("gewichte.min_wahrscheinlichkeit" in f for f in fehler)


def test_weg_mit_punkten_ist_gewogen():
    o = _ort_rw().ortsfragen[0]
    assert o.weg_gewogen and not o.weg_hart


def test_altes_regelwerk_bleibt_gueltig_und_vollstaendig():
    rw = Regelwerk.from_dict(regelwerk_mit_orten())
    assert rw.validate() == []
    daten = rw.to_dict()
    assert daten["ortsfragen"][0]["weg"][0]["punkte"] is None
    assert daten["ortsfragen"][0]["gewichte"]["belegt"] == ORT_GEWICHTE["belegt"]
    # Rundweg: exportiertes Regelwerk lässt sich wieder laden
    assert Regelwerk.from_dict(daten).to_dict() == daten


# --- Schema -------------------------------------------------------------------


def _felder(cls) -> set[str]:
    return {f.name for f in fields(cls)}


def test_schema_kennt_alle_felder():
    s = regelwerk_schema()
    p = s["properties"]
    assert set(p) == _felder(Regelwerk)
    assert set(p["fragen"]["items"]["properties"]) == _felder(Frage)
    assert set(p["hinweise"]["items"]["properties"]) == _felder(Hinweis)
    assert set(p["raeume"]["items"]["properties"]) == _felder(Raum)
    assert set(p["ortsfragen"]["items"]["properties"]) == _felder(Ortsfrage)
    assert set(p["orthinweise"]["items"]["properties"]) == _felder(OrtHinweis)
    assert set(p["merkmale"]["items"]["properties"]) == _felder(Merkmal)
    z = p["zustaende"]["items"]["properties"]
    assert set(z) == _felder(Zustand)
    assert set(z["tore"]["items"]["properties"]) == _felder(Tor)
    assert set(z["beobachtungen"]["items"]["properties"]) == _felder(Beobachtung)
    assert set(z["ursachen"]["items"]["properties"]) == _felder(Ursache)
    assert set(p["anker"]["items"]["properties"]) == _felder(Anker)
    assert set(p["gewohnheiten"]["items"]["properties"]) == _felder(Gewohnheit)
    bed = p["hinweise"]["items"]["properties"]["bedingung"]["properties"]
    assert set(bed) == _felder(Bedingung)
    ort = p["ortsfragen"]["items"]["properties"]
    assert set(ort["gewichte"]["properties"]) == _felder(Gewichte) == set(ORT_GEWICHTE_GRENZEN)
    assert set(ort["weg"]["items"]["properties"]) == _felder(Bedingt)
    assert set(p["hinweise"]["items"]["properties"]["bedingung"]["properties"]) == _felder(Bedingung)


# --- Katalog ------------------------------------------------------------------


def _eintraege() -> list[dict]:
    return [
        {
            "entity_id": "binary_sensor.radar_a",
            "name": "Radar A",
            "bereich": "raum_a",
            "attributes": {"personen": 2},
        },
        {"entity_id": "device_tracker.telefon_x", "name": "Telefon von X", "bereich": None, "attributes": {}},
        {"entity_id": "script.ablauf", "name": "Ablauf", "bereich": "raum_a", "attributes": {}},
        {
            "entity_id": "sensor.temp_a",
            "name": "Temperatur",
            "bereich": "raum_a",
            "attributes": {"device_class": "temperature", "unit_of_measurement": "°C"},
        },
    ]


def test_katalog_nur_lesbare_quellen():
    k = baue_katalog(_eintraege(), {"binary_sensor.radar_a"})
    ids = [q.entity_id for q in k]
    assert "script.ablauf" not in ids  # nichts zum Ablesen, keine Quelle
    radar = next(q for q in k if q.entity_id == "binary_sensor.radar_a")
    assert radar.im_regelwerk and "personen" in radar.attribute and radar.zustaende == ["on", "off"]


def test_katalog_anonym_ohne_namen_und_rueckweg():
    k = baue_katalog(_eintraege(), set())
    anonym, zuordnung = anonymisiere(k)
    text = repr(anonym)
    assert "Telefon von X" not in text and "telefon_x" not in text
    vorschlag = {"weg": [{"quelle": anonym[0]["quelle"]}], "falsch": "q999"}
    echt, unbekannt = setze_quellen_ein(vorschlag, zuordnung)
    assert echt["weg"][0]["quelle"] == zuordnung[anonym[0]["quelle"]]
    assert unbekannt == ["q999"]
    # und zurück: ein bestehendes Regelwerk für die KI verstecken
    assert verstecke_quellen(echt, zuordnung)["weg"][0]["quelle"] == anonym[0]["quelle"]


# --- simulierte Home-Assistant-Instanz ------------------------------------------


async def test_halsband_vergessen_tier_bleibt_daheim(hass, setup):
    """Tracker meldet weg (gewogen), im Raum B sind zwei Figuren: das Tier ist in B."""
    rw = regelwerk_mit_orten()
    tier = rw["ortsfragen"][1]
    tier["weg"] = [
        {
            "name": "Tracker nicht daheim",
            "quelle": "device_tracker.tier",
            "bedingung": {"art": "zustand_nicht", "wert": "home"},
            "punkte": 3,
        }
    ]
    rw["orthinweise"].append(
        {
            "id": "zweite_figur_b",
            "ortsfrage": "tier_raum",
            "raum": "raum_b",
            "name": "zweite Figur in B",
            "quelle": "binary_sensor.belegt_b",
            "bedingung": {"art": "zahl_ueber", "wert": 1.5, "attribut": "personen"},
            "punkte": 2.5,
        }
    )
    hass.states.async_set("device_tracker.tier", "not_home")
    await _setze(hass, a="off", b="on", pb=2)
    await setup(rw)
    assert hass.states.get(TIER).state == "raum_b"
    # Niemand mehr zu sehen: jetzt gewinnt der Tracker
    await _setze(hass, a="off", b="off", pb=0)
    hass.states.async_set("device_tracker.tier", "not_home", {"x": 1})
    await hass.async_block_till_done()
    assert hass.states.get(TIER).state in (ORT_WEG, "raum_b")  # Gedächtnis darf kurz halten


async def test_websocket_schema_und_katalog(hass, setup, hass_ws_client):
    await setup(beispiel_regelwerk())
    hass.states.async_set("binary_sensor.radar_a", "on", {"friendly_name": "Radar Name"})
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/schema"})
    antwort = await client.receive_json()
    assert antwort["success"] and antwort["result"]["title"] == "HomeBrain-Regelwerk"
    await client.send_json_auto_id({"type": "homebrain/katalog", "anonym": True})
    antwort = await client.receive_json()
    assert antwort["success"]
    quellen = antwort["result"]["quellen"]
    assert quellen and all(q["quelle"].startswith("q") for q in quellen)
    assert "Radar Name" not in repr(quellen) and "radar_a" not in repr(quellen)
