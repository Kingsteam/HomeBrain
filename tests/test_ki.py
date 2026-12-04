"""0.7: Umschlüsseln für die KI, Messpunkte bewerten, KI-Dialog, Panel.

Alle Geräte simuliert, keine Hausdaten. Die Namen in diesen Tests sind erfunden;
geprüft wird, dass keiner davon in dem Text landet, der an die KI ginge.
"""

from __future__ import annotations

from datetime import timedelta
import json
from typing import Any

from custom_components.homebrain import websocket as ws
from custom_components.homebrain.anonym import (
    Schluessel,
    bereinige_text,
    fehler_anonym,
    katalog_anonym,
    merke_regelwerk,
    pruefpunkte_anonym,
    regelwerk_anonym,
)
from custom_components.homebrain.bewertung import ablation, bewerte_kanten, kandidaten, quellen_statistik
from custom_components.homebrain.katalog import baue_katalog
from custom_components.homebrain.ki import (
    AntwortFehler,
    baue_anfrage,
    baue_entwurf,
    katalog_tabelle,
    lies_antwort,
    lies_antwort_genau,
)
from custom_components.homebrain.nachrechner import Meldung
from custom_components.homebrain.regelwerk import Regelwerk
from custom_components.homebrain.schema import regelwerk_schema
from custom_components.homebrain.woerter import bezeichnung, pruefe_woerter

from .test_schlussnetz import T0, anker_regelwerk, radar_regelwerk, s

GEHEIM = ("Erika", "Mustermann", "erika", "Kinderzimmer", "kinderzimmer", "Waldi", "waldi")


def persoenliches_regelwerk() -> dict[str, Any]:
    """Ein Regelwerk voller (erfundener) Namen in Kennungen, Texten und Zuständen."""
    return {
        "raeume": [
            {
                "id": "kinderzimmer",
                "name": "Kinderzimmer von Erika",
                "belegt": "binary_sensor.radar_kinderzimmer",
            },
            {"id": "flur", "name": "Flur", "belegt": "binary_sensor.radar_flur"},
        ],
        "merkmale": [
            {
                "id": "erika_tuer",
                "name": "Erikas Tür war offen",
                "quelle": "binary_sensor.tuer_kinderzimmer_erika",
                "nachwirkung_s": 60,
            }
        ],
        "fragen": [
            {"id": "erika_schlaeft", "name": "Erika schläft", "beschreibung": "Erika Mustermann im Bett"}
        ],
        "hinweise": [
            {
                "id": "erika_handy",
                "frage": "erika_schlaeft",
                "name": "Handy von Erika lädt",
                "quelle": "sensor.handy_erika_ladezustand",
                "bedingung": {"art": "zustand_ist", "wert": "Lädt bei Erika"},
                "punkte": 2,
                "gruppe": "erika_geraete",
            },
            {
                "id": "tuer_zu",
                "frage": "erika_schlaeft",
                "quelle": "merkmal.erika_tuer",
                "punkte": -2,
                "punkte_nein": 1,
            },
        ],
        "ortsfragen": [{"id": "waldi_ort", "name": "Wo ist Waldi", "art": "tier"}],
        "zustaende": [
            {
                "id": "waldi_lage",
                "name": "Waldi",
                "werte": ["kinderzimmer", "bei_erika", "weg"],
                "wege": {"kinderzimmer": ["bei_erika"], "bei_erika": ["kinderzimmer", "weg"]},
                "ursachen": [{"id": "sender_an_waldi", "name": "Sender an Waldi"}],
                "beobachtungen": [
                    {
                        "id": "waldi_fern",
                        "name": "Waldis Sender fern",
                        "quelle": "device_tracker.waldi",
                        "bedingung": {"art": "zustand_nicht", "wert": "home"},
                        "wert": "weg",
                        "ursache": "sender_an_waldi",
                    }
                ],
            }
        ],
        "anker": [
            {
                "id": "erika_taste",
                "name": "Erikas Nachtlicht",
                "quelle": "event.nachtlicht_erika",
                "knoten": "erika_schlaeft",
                "wert": "on",
            }
        ],
        "gewohnheiten": [{"id": "erika_abend", "knoten": "erika_schlaeft", "stunden": [0.5] * 24}],
        "geaendert_von": "Erika Mustermann",
        "grund": "Erika wollte das so",
    }


def _ohne_geheimes(x: Any) -> None:
    text = json.dumps(x, ensure_ascii=False)
    for wort in GEHEIM:
        assert wort not in text, f"{wort!r} ginge an die KI"


# --- Umschlüsseln ---------------------------------------------------------------


def test_regelwerk_geht_ohne_namen_hinaus_und_kommt_gleich_zurueck():
    daten = Regelwerk.from_dict(persoenliches_regelwerk())
    assert daten.validate() == []
    s_ = Schluessel()
    anonym = regelwerk_anonym(s_, daten.to_dict())
    _ohne_geheimes(anonym)
    # technische Schlüssel statt Kennungen, das Format bleibt lesbar
    assert anonym["fragen"][0]["id"] == "f01" and anonym["fragen"][0]["name"] == "schläft"  # ohne Person
    assert (
        anonym["hinweise"][0]["quelle"].startswith("q") and anonym["hinweise"][1]["quelle"] == "merkmal.m01"
    )
    assert anonym["hinweise"][0]["bedingung"]["wert"].startswith("s")  # freier Zustandstext
    assert anonym["hinweise"][1]["bedingung"]["wert"] == "on"  # harmloser Zustand bleibt
    assert anonym["zustaende"][0]["werte"][0] == "r01"  # Wert ist ein Raum
    assert set(anonym["zustaende"][0]["wege"]) == {"r01", "w01"}
    assert anonym["zustaende"][0]["werte"][2] == "weg"  # festes Wort bleibt
    # Rückweg: Kennungen und Quellen stimmen wieder (Freitext bleibt leer)
    zurueck = s_.zurueck(anonym)
    echt = daten.to_dict()
    assert zurueck["hinweise"][0]["quelle"] == "sensor.handy_erika_ladezustand"
    assert zurueck["hinweise"][0]["bedingung"]["wert"] == "Lädt bei Erika"
    assert zurueck["zustaende"][0]["wege"] == echt["zustaende"][0]["wege"]
    assert [f["id"] for f in zurueck["fragen"]] == ["erika_schlaeft"]


def test_unbekannter_text_wird_immer_zum_schluessel():
    s_ = Schluessel()
    assert s_.text("on") == "on" and s_.text("22:30") == "22:30" and s_.text("1.5") == "1.5"
    assert s_.text("Erika ist da") == "s01" and s_.text("Erika ist da") == "s01"
    assert s_.wandle({"Erika": {"punkte": 2, "Waldi": "weg"}}) == {"s02": {"punkte": 2, "s03": "weg"}}
    assert s_.text("binary_sensor.homebrain_erika_schlaeft").startswith("binary_sensor.homebrain_s")


def test_katalog_und_pruefpunkte_anonym():
    katalog = baue_katalog(
        [
            {
                "entity_id": "binary_sensor.radar_kinderzimmer",
                "name": "Radar Kinderzimmer Erika",
                "bereich": "kinderzimmer",
                "attributes": {"device_class": "occupancy"},
            },
            {
                "entity_id": "input_select.erika_modus",
                "name": "Erika Modus",
                "bereich": None,
                "attributes": {"options": ["Erika lernt", "off"]},
            },
        ],
        set(),
    )
    s_ = Schluessel()
    anonym = katalog_anonym(s_, katalog)
    _ohne_geheimes(anonym)
    assert anonym[0] == {
        "quelle": "q001",
        "bereich": "r01",
        "domaene": "binary_sensor",
        "geraeteklasse": "occupancy",
        "einheit": None,
        "zustaende": ["on", "off"],
        "attribute": [],
        "im_regelwerk": False,
        "plattform": None,
        "bezeichnung": "radar",
        "aktuell": None,
    }
    assert anonym[1]["zustaende"] == ["s01", "off"] and anonym[1]["bezeichnung"] == "modus"
    punkte = [
        {
            "zeit": "2026-01-05T22:15:00+00:00",
            "knoten": "erika_schlaeft",
            "vermutung": "off",
            "richtig": "on",
            "sicherheit": 70,
            "kanten": {"erika_handy": 2.0},
        },
        {
            "zeit": "2026-01-10T08:00:00+00:00",
            "knoten": "waldi_ort",
            "vermutung": "kinderzimmer",
            "richtig": "kinderzimmer",
            "kanten": {"kinderzimmer": {"Kamera sieht Waldi": 3.0}},
        },
    ]
    aus = pruefpunkte_anonym(s_, punkte)
    _ohne_geheimes(aus)
    assert "2026" not in json.dumps(aus)  # kein Datum
    assert aus[0]["stunde"] == 22 and aus[0]["tagtyp"] == "werktag" and aus[0]["abstand_s"] == 0
    assert aus[1]["tagtyp"] == "wochenende" and aus[1]["treffer"] is True
    assert aus[1]["knoten"] != aus[0]["knoten"]


def test_freitext_des_nutzers_wird_bereinigt():
    s_ = Schluessel()
    namen = {"Erika Mustermann": "p01", "Erika": "p01", "Kinderzimmer": "r01", "Waldi": "p02"}
    text = bereinige_text(s_, "Ich will wissen, ob Erika im Kinderzimmer schläft und wo waldi ist.", namen)
    assert text == "Ich will wissen, ob p01 im r01 schläft und wo p02 ist."
    assert bereinige_text(s_, "Erikas Zimmer", namen) == "Erikas Zimmer"  # nur ganze Wörter


# --- Bezeichnung der Quellen (ab 0.8.1) -----------------------------------------


def test_bezeichnung_nur_harmlose_woerter():
    namen = {
        "Kinderzimmer von Erika": "r01",
        "Kinderzimmer": "r01",
        "Erika Mustermann": "p01",
        "Erika": "p01",
    }
    # Zone eines Radars: Was sie ist, bleibt; Raum und Person werden zu Schlüsseln
    text, weg = bezeichnung(["Sofa Zone Kinderzimmer", "radar_kinderzimmer_sofa_belegt"], namen)
    assert text == "sofa zone r01 radar belegt" and weg == []
    text, weg = bezeichnung(["Erikas Bettrand rechts", "kinderzimmer_von_erika_bettrand_rechts"], namen)
    assert text == "p01 bettrand rechts r01" and weg == []
    # Unbekanntes (Haustier, Hersteller, Seriennummer) fällt weg und wird nur im Haus gezeigt
    text, weg = bezeichnung(["Waldi Körbchen", "ua_g3_pro_eb35_waldi_korb"], namen)
    assert text == "körbchen korb" and "waldi" in weg and "eb35" in weg
    for geheim in GEHEIM:
        assert geheim.lower() not in text
    # zusammengesetzte Wörter, Umlaute in Kennungen, eigene erlaubte Wörter
    assert bezeichnung(["Terrassentürkontakt", "kuechenfenster_kontakt"], {"Küche": "r02"})[0] == (
        "terrassentür kontakt r02 fenster"
    )
    assert (
        bezeichnung(["Leseecke"], {})[0] == ""
        and bezeichnung(["Leseecke"], {}, ["leseecke"])[0] == "leseecke"
    )
    assert pruefe_woerter(["Leseecke, Hochbett", "zone9", "x", "leseecke"]) == ["leseecke", "hochbett"]


def test_katalog_ohne_nebensachen_mit_geraeten():
    eintraege = [
        {"entity_id": "sensor.akku_a", "name": "Akku", "bereich": None, "nebensache": True, "attributes": {}},
        {"entity_id": "sensor.akku_b", "name": "Akku", "bereich": None, "nebensache": True, "attributes": {}},
        {"entity_id": "light.lampe", "name": "Lampe", "bereich": "a", "zustand": "on", "attributes": {}},
        {
            "entity_id": "assist_satellite.box",
            "name": "Box",
            "bereich": "a",
            "zustand": "listening",
            "plattform": "esphome",
            "attributes": {},
        },
        {"entity_id": "script.ablauf", "name": "Ablauf", "bereich": None, "attributes": {}},
    ]
    k = baue_katalog(eintraege, {"sensor.akku_b"})
    # was das Regelwerk nutzt, steht vorn und bleibt, auch wenn es eine Nebensache ist
    assert [q.entity_id for q in k] == ["sensor.akku_b", "assist_satellite.box", "light.lampe"]
    s_ = Schluessel()
    weg: dict[str, list[str]] = {}
    anonym = katalog_anonym(s_, k, {}, (), weg)
    box = anonym[1]
    assert box["plattform"] == "esphome" and box["aktuell"] == "listening" and box["bezeichnung"] == "box"
    tabelle = katalog_tabelle(anonym)
    kopf, *zeilen = tabelle.split("\n")
    assert kopf.startswith("quelle|bereich|domaene") and len(zeilen) == 3
    assert "q002|r01|assist_satellite||esphome|box||listening|||" in zeilen
    assert zeilen[-1].startswith("q001|") and zeilen[-1].endswith("|ja")  # ohne Raum zuletzt, schon im Netz


def test_statistik_fuer_vorgeschlagene_messgroessen():
    meldungen = [
        Meldung(s(i * 600), "sensor.lux", str(wert)) for i, wert in enumerate([2, 4, 50, 300, 320, 310])
    ]
    meldungen += [Meldung(s(0), "binary_sensor.zone", "off"), Meldung(s(900), "binary_sensor.zone", "on")]
    meldungen += [Meldung(s(2700), "binary_sensor.zone", "unavailable")]
    st = quellen_statistik(meldungen, s(0), s(3600))
    assert st["sensor.lux"]["art"] == "zahl"
    assert (
        st["sensor.lux"]["min"] == 2 and st["sensor.lux"]["max"] == 320 and st["sensor.lux"]["median"] == 300
    )
    zone = st["binary_sensor.zone"]
    assert zone["art"] == "zustand" and zone["zeitanteile"] == {"on": 0.5, "off": 0.25, "unavailable": 0.25}
    assert zone["unbekannt_anteil"] == 0.25 and zone["meldungen"] == 3


# --- Messpunkte bewerten --------------------------------------------------------


def _punkt(sek: float, richtig: str, **kanten: float) -> dict[str, Any]:
    return {"zeit": s(sek).isoformat(), "knoten": "mensch_raum_a", "richtig": richtig, "kanten": kanten}


def test_bewertung_traegt_schadet_stumm():
    rw = Regelwerk.from_dict(radar_regelwerk())
    punkte = [
        _punkt(
            i * 600,
            "on" if i % 2 else "off",
            radar_belegt=3.0 if i % 2 else -3.0,
            kamera_tier=-4.0 if i % 2 else 0.0,
        )
        for i in range(8)
    ]
    je = {z["kante"]: z for z in bewerte_kanten(rw, punkte)}
    assert je["radar_belegt"]["urteil"] == "trägt" and je["radar_belegt"]["anteil"] == 1.0
    assert je["kamera_tier"]["urteil"] == "schadet" and je["kamera_tier"]["falsch"] == 4
    assert je["person_im_bett"]["urteil"] == "stumm" and je["person_im_bett"]["still"] == 8
    assert bewerte_kanten(rw, punkte[:3])[0]["urteil"] == "zu wenig Prüfpunkte"


def test_bewertung_zustandsknoten_und_ortsfrage():
    rw = Regelwerk.from_dict(anker_regelwerk())
    punkte = [
        {
            "zeit": s(i).isoformat(),
            "knoten": "tier_wo",
            "richtig": "innen",
            "kanten": {"radar_innen": 1.0, "kamera_flur": 0.0},
        }
        for i in range(6)
    ]
    je = {z["kante"]: z for z in bewerte_kanten(rw, punkte)}
    assert je["radar_innen"]["urteil"] == "trägt" and je["kamera_flur"]["urteil"] == "stumm"


def _verlauf(tage: int) -> tuple[list[Meldung], list[dict[str, Any]]]:
    """Radar zeigt die Wahrheit, die Kamera schlägt jeden Abend falsch an. Ein Schalter folgt der Wahrheit."""
    start = T0 - timedelta(hours=12)
    meldungen = [
        Meldung(start, "binary_sensor.radar_a", "off"),
        Meldung(start, "binary_sensor.kamera_a_tier", "off"),
        Meldung(start, "binary_sensor.stuhl", "off"),
        Meldung(start, "sensor.temperatur", "20.1"),
    ]
    wahrheit = []
    for tag in range(tage):
        t = start + timedelta(days=tag)
        meldungen += [
            Meldung(t + timedelta(hours=8), "binary_sensor.radar_a", "on"),
            Meldung(t + timedelta(hours=8, minutes=5), "binary_sensor.stuhl", "on"),
            Meldung(t + timedelta(hours=18), "binary_sensor.kamera_a_tier", "on"),
            Meldung(t + timedelta(hours=20), "binary_sensor.radar_a", "off"),
            Meldung(t + timedelta(hours=20), "binary_sensor.stuhl", "off"),
            Meldung(t + timedelta(hours=20), "binary_sensor.kamera_a_tier", "off"),
            Meldung(t + timedelta(hours=9), "sensor.temperatur", f"2{tag}.5"),
        ]
        wahrheit += [
            {"zeit": t + timedelta(hours=12), "knoten": "mensch_raum_a", "wert": "on"},
            {"zeit": t + timedelta(hours=19), "knoten": "mensch_raum_a", "wert": "on"},
            {"zeit": t + timedelta(hours=23), "knoten": "mensch_raum_a", "wert": "off"},
        ]
    return meldungen, wahrheit


def test_ablation_zeigt_welche_kante_schadet():
    meldungen, wahrheit = _verlauf(3)
    start = T0 - timedelta(hours=12)
    kanten = [
        {"knoten": "mensch_raum_a", "kante": "radar_belegt", "art": "hinweis"},
        {"knoten": "mensch_raum_a", "kante": "kamera_tier", "art": "hinweis"},
        {"knoten": "mensch_raum_a", "kante": "person_im_bett", "art": "hinweis"},
        {"knoten": "mensch_raum_a", "kante": "gibt_es_nicht", "art": "hinweis"},
    ]
    aus = ablation(radar_regelwerk(), kanten, meldungen, start, start + timedelta(days=3), wahrheit=wahrheit)
    je = {a["kante"]: a for a in aus}
    assert set(je) == {"radar_belegt", "kamera_tier", "person_im_bett"}
    assert je["radar_belegt"]["urteil"] == "nötig"
    assert je["kamera_tier"]["urteil"] == "schadet" and je["kamera_tier"]["treffer_ohne"] == 9
    assert je["person_im_bett"]["urteil"] == "entbehrlich"


def test_kandidaten_finden_die_passende_quelle():
    meldungen, wahrheit = _verlauf(4)
    punkte = [{"zeit": w["zeit"].isoformat(), "knoten": w["knoten"], "richtig": w["wert"]} for w in wahrheit]
    benutzt = {"binary_sensor.radar_a", "binary_sensor.kamera_a_tier"}
    aus = kandidaten(punkte, meldungen, benutzt)
    beste = aus[0]
    assert (
        beste["quelle"] == "binary_sensor.stuhl"
        and beste["trifft_bei_wahr"] == 1.0
        and beste["trifft_sonst"] == 0.0
    )
    assert beste["vorschlag_punkte"] == 3.0 and beste["n"] == 12
    assert {k["quelle"] for k in aus} == {
        "binary_sensor.stuhl"
    }  # Temperatur hat zu viele Stufen, Radar ist benutzt
    assert kandidaten(punkte[:5], meldungen, benutzt) == []  # zu wenige Prüfpunkte


# --- KI-Dialog (rein) -----------------------------------------------------------


def test_anfrage_enthaelt_nur_umgeschluesseltes():
    s_ = Schluessel()
    netz = regelwerk_anonym(s_, Regelwerk.from_dict(persoenliches_regelwerk()).to_dict())
    ziel = bereinige_text(s_, "Schläft Erika?", {"Erika": s_.gib("person:Erika", "p")})
    text = baue_anfrage(
        ziel, [{"rolle": "ki", "text": "Welcher Raum?"}], [], regelwerk_schema(), netz, {"n": 1}
    )
    for wort in GEHEIM:
        assert wort not in text
    assert "Schläft p01?" in text and "Du: Welcher Raum?" in text and "## Bestehendes Netz" in text
    text = baue_anfrage(
        ziel, [], [], regelwerk_schema(), netz, vorschlaege=[{"quelle": "q009"}], ist_entwurf=True
    )
    assert "## Entwurf (dein letzter Vorschlag" in text and "## Bestehendes Netz" not in text
    assert '## Vom Bewohner vorgeschlagene Messpunkte\n{"quelle":"q009"}' in text


def test_antwort_lesen():
    assert lies_antwort('Gern!\n```json\n{"rueckfrage": "Wo?"}\n```')["rueckfrage"] == "Wo?"
    assert lies_antwort('Hier: {"erklaerung": "x"} Ende')["erklaerung"] == "x"
    for kaputt in ("kein json", "[1, 2]"):
        try:
            lies_antwort(kaputt)
        except ValueError:
            continue
        raise AssertionError(kaputt)


def test_entwurf_aus_ki_antwort():
    echt = Regelwerk.from_dict(persoenliches_regelwerk()).to_dict()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    q_tuer = s_.hin["binary_sensor.tuer_kinderzimmer_erika"]
    antwort = {
        "rueckfrage": None,
        "erklaerung": "f01 bekommt eine Kante aus q-Tür und ein Tageszeit-Merkmal.",
        "hinzufuegen": {
            "merkmale": [{"id": "nacht", "name": "Nacht", "art": "uhrzeit", "von": "21:00", "bis": "06:00"}],
            "hinweise": [
                {"id": "nachts", "frage": "f01", "quelle": "merkmal.nacht", "punkte": 2, "punkte_nein": -1},
                {"id": "tuer_direkt", "frage": "f01", "quelle": q_tuer, "punkte": -1, "gruppe": "tuer"},
            ],
        },
        "aendern": [{"art": "hinweis", "id": "h01", "felder": {"punkte": 1.5}}],
        "entfernen": [{"art": "gewohnheit", "id": "g01"}, {"art": "hinweis", "id": "h99"}],
        "messpunkte_fehlen": ["Ein Bettsensor in r01 würde helfen"],
    }
    e = baue_entwurf(echt, antwort, s_)
    assert [a["id"] for a in e["aenderungen"]] == [
        "nacht",
        "nachts",
        "tuer_direkt",
        "erika_handy",
        "erika_abend",
    ]
    assert len(e["fehler"]) == 1 and "h99" in e["fehler"][0]
    neu = Regelwerk.from_dict(e["entwurf"])
    assert neu.validate() == []
    je = {h.id: h for h in neu.hinweise}
    assert (
        je["tuer_direkt"].quelle == "binary_sensor.tuer_kinderzimmer_erika"
        and je["tuer_direkt"].herkunft == "KI"
    )
    assert je["nachts"].frage == "erika_schlaeft" and je["erika_handy"].punkte == 1.5
    assert neu.gewohnheiten == []
    # Tür direkt und Merkmal „Tür war offen“ beruhen auf demselben Sensor: Warnung
    assert any("tuer_kinderzimmer_erika" in w for w in e["warnungen"])
    assert echt["hinweise"][0]["punkte"] == 2  # das geltende Regelwerk bleibt unberührt


def test_entwurf_meldet_erfundene_quelle_und_fehlenden_anker():
    echt = radar_regelwerk()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    antwort = {
        "hinzufuegen": {
            "fragen": [{"id": "neu", "name": "Neu"}],
            "hinweise": [{"id": "erfunden", "frage": "neu", "quelle": "q777", "punkte": 2}],
        }
    }
    e = baue_entwurf(echt, antwort, s_)
    assert any("q777" in f for f in e["fehler"])
    antwort["hinzufuegen"]["hinweise"][0]["quelle"] = s_.hin["binary_sensor.radar_a"]
    e = baue_entwurf(echt, antwort, s_)
    assert e["fehler"] == [] and any("keinen sicheren Moment" in w for w in e["warnungen"])
    nur_frage = baue_entwurf(echt, {"rueckfrage": "In welchem Raum?"}, s_)
    assert nur_frage["rueckfrage"] == "In welchem Raum?" and nur_frage["entwurf"] is None


# --- in Home Assistant ----------------------------------------------------------


async def _bereit(hass, setup, monkeypatch) -> None:
    hass.states.async_set(
        "binary_sensor.radar_kinderzimmer", "on", {"friendly_name": "Radar Kinderzimmer Erika"}
    )
    hass.states.async_set(
        "binary_sensor.tuer_kinderzimmer_erika", "off", {"friendly_name": "Tür Erika", "device_class": "door"}
    )
    hass.states.async_set("sensor.handy_erika_ladezustand", "Lädt bei Erika")
    hass.states.async_set("person.erika", "home", {"friendly_name": "Erika Mustermann"})
    hass.states.async_set("binary_sensor.stuhl", "off", {"friendly_name": "Stuhl Erika"})
    await setup(persoenliches_regelwerk())

    async def lade(_hass, start, _ende, quellen):
        return [Meldung(start, q, "off") for q in quellen]

    monkeypatch.setattr(ws, "async_lade_meldungen", lade)


async def test_ki_anfrage_ueber_websocket_ist_anonym(hass, setup, hass_ws_client, monkeypatch):
    await _bereit(hass, setup, monkeypatch)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "homebrain/ki/anfrage",
            "ziel": "Schläft Erika im Kinderzimmer? Der Stuhl Erika ist ein guter Sensor.",
            "dialog": [{"rolle": "nutzer", "text": "Erika Mustermann geht um 21 Uhr ins Bett"}],
            "mit_daten": True,
        }
    )
    r = await client.receive_json()
    assert r["success"], r
    text = r["result"]["anfrage"]
    for wort in GEHEIM:
        assert wort not in text, wort
    assert "## Datenauszug" in text and "## Sensorkatalog" in text
    assert "geht um 21 Uhr ins Bett" in text
    # Die Legende ist nur für die eigene Oberfläche: Klartext steht dort, aber nicht in der Anfrage
    legende = r["result"]["legende"]
    assert legende and all(z["schluessel"].startswith("q") and z["klartext"] not in text for z in legende)

    # Antwort von Hand einfügen: Schlüssel werden zurückgesetzt, gespeichert wird nichts
    f = next(z for z in text.split('"') if z == "f01")
    antwort = {
        "erklaerung": f"{f} wird vorsichtiger.",
        "aendern": [{"art": "hinweis", "id": "h01", "felder": {"punkte": 1}}],
    }
    await client.send_json_auto_id({"type": "homebrain/ki/antwort", "text": json.dumps(antwort)})
    e = (await client.receive_json())["result"]
    assert e["erklaerung"] == "„Erika schläft“ wird vorsichtiger."
    assert [{k: v for k, v in a.items() if k != "text"} for a in e["aenderungen"]] == [
        {"aktion": "aendern", "art": "hinweis", "id": "erika_handy", "name": "Handy von Erika lädt"}
    ]
    assert e["aenderungen"][0]["text"].endswith("(Punkte 2 → 1)")  # Klartext, nur im Haus
    assert e["entwurf"]["hinweise"][0]["punkte"] == 1
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    assert (await client.receive_json())["result"]["hinweise"][0]["punkte"] == 2

    await client.send_json_auto_id({"type": "homebrain/ki/senden", "ziel": "Schläft Erika?"})
    assert (await client.receive_json())["error"]["code"] == "ki_fehler"


async def test_ki_senden_mit_ki_dienst(hass, setup, hass_ws_client, monkeypatch):
    from homeassistant.core import SupportsResponse

    await _bereit(hass, setup, monkeypatch)
    gesehen: list[str] = []

    async def dienst(call):
        gesehen.append(call.data["instructions"])
        return {"data": json.dumps({"rueckfrage": "In welchem Raum (r01 oder r02)?"})}

    hass.services.async_register("ai_task", "generate_data", dienst, supports_response=SupportsResponse.ONLY)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "homebrain/ki/senden", "ziel": "Wo ist Waldi, wenn Erika schläft?"}
    )
    r = await client.receive_json()
    assert r["success"], r
    assert r["result"]["rueckfrage"] == "In welchem Raum („Kinderzimmer von Erika“ oder „Flur“)?"
    assert len(gesehen) == 1
    for wort in GEHEIM:
        assert wort not in gesehen[0], wort


async def test_netz_und_bewertung_ueber_websocket(hass, setup, hass_ws_client, monkeypatch):
    await _bereit(hass, setup, monkeypatch)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/netz"})
    netz = (await client.receive_json())["result"]
    assert set(netz["antworten"]) == {"erika_schlaeft", "waldi_ort", "waldi_lage"}
    assert netz["merkmale"]["erika_tuer"]["antwort"] == "off"
    assert netz["quellen"]["binary_sensor.tuer_kinderzimmer_erika"]["name"] == "Tür Erika"
    assert netz["quellen"]["binary_sensor.tuer_kinderzimmer_erika"]["klasse"] == "door"
    await client.send_json_auto_id(
        {"type": "homebrain/bewertung", "tage": 1, "ablation": True, "kandidaten": True}
    )
    r = await client.receive_json()
    assert r["success"], r
    assert {"bewertung", "gesundheit", "kennzahlen", "ablation", "kandidaten"} <= set(r["result"])


async def test_panel_ist_angemeldet(hass, setup):
    await setup(radar_regelwerk())
    assert "homebrain" in hass.data["frontend_panels"]
    panel = hass.data["frontend_panels"]["homebrain"]
    assert panel.require_admin and "homebrain-panel.js?v=" in panel.config["_panel_custom"]["module_url"]


async def test_dialog_mit_vorgeschlagener_messgroesse_und_entwurf(hass, setup, hass_ws_client, monkeypatch):
    """Der Bewohner schlägt eine Messgröße vor; die nächste Runde baut auf dem Entwurf auf."""
    await _bereit(hass, setup, monkeypatch)
    hass.states.async_set("binary_sensor.sofa_erika", "on", {"friendly_name": "Sofa Zone Erika"})
    hass.states.async_set("light.stehlampe", "off", {"friendly_name": "Stehlampe"})

    async def lade(_hass, start, _ende, quellen):
        return [Meldung(start, q, "off") for q in quellen] + [
            Meldung(start + timedelta(hours=1), q, "on") for q in quellen
        ]

    monkeypatch.setattr(ws, "async_lade_meldungen", lade)
    client = await hass_ws_client(hass)
    anfrage = {
        "type": "homebrain/ki/anfrage",
        "ziel": "Erika schläft besser erkennen.",
        "vorschlaege": ["binary_sensor.sofa_erika", "sensor.gibt_es_nicht"],
        "dialog": [
            {"rolle": "ki", "text": "Welche Quelle? Vorgeschlagen: neu hinweis tuer_zu, merkmal flur."},
            {"rolle": "nutzer", "text": "Die Stehlampe", "vorschlaege": ["light.stehlampe"]},
        ],
    }
    await client.send_json_auto_id(anfrage)
    r = (await client.receive_json())["result"]
    text = r["anfrage"]
    for wort in GEHEIM:
        assert wort not in text, wort
    je = {z["klartext"]: z for z in r["legende"]}
    sofa, lampe = je["binary_sensor.sofa_erika"], je["light.stehlampe"]
    assert sofa["bezeichnung"] == "sofa zone p01" and lampe["bezeichnung"] == "stehlampe"
    assert f"[schlägt als Messpunkt vor: {sofa['schluessel']}]" in text
    assert (
        f"Bewohner: q-Stehlampe [schlägt als Messpunkt vor: {lampe['schluessel']}]".replace(
            "q-Stehlampe", f"Die {lampe['schluessel']}"
        )
        in text
    )
    assert "Du: Welche Quelle? Vorgeschlagen: neu hinweis h02, merkmal r02." in text  # Kennungen der KI
    abschnitt = text.split("## Vom Bewohner vorgeschlagene Messpunkte\n")[1].split("\n\n")[0]
    zeilen = [json.loads(z) for z in abschnitt.split("\n")]
    assert [z["quelle"] for z in zeilen] == [sofa["schluessel"], lampe["schluessel"]]
    assert zeilen[0]["statistik"]["art"] == "zustand" and set(zeilen[0]["statistik"]["zeitanteile"]) == {
        "on",
        "off",
    }
    assert f"{lampe['schluessel']}||light|||stehlampe||off" in text  # Lampen stehen jetzt im Katalog
    assert "homebrain" not in text.split("## Sensorkatalog")[1].split("##")[0]  # eigene Ausgaben fehlen

    # Runde 1: Die KI baut die vorgeschlagene Quelle ein. Gespeichert wird nichts.
    antwort = {
        "erklaerung": "Sofa spricht dagegen.",
        "hinzufuegen": {
            "hinweise": [{"id": "sofa_belegt", "frage": "f01", "quelle": sofa["schluessel"], "punkte": -2}]
        },
    }
    await client.send_json_auto_id({"type": "homebrain/ki/antwort", "text": json.dumps(antwort)})
    e1 = (await client.receive_json())["result"]
    assert e1["fehler"] == [] and e1["entwurf"]["hinweise"][-1]["quelle"] == "binary_sensor.sofa_erika"

    # Runde 2: Der Entwurf geht als Grundlage mit; die KI ändert ihren eigenen Vorschlag weiter
    await client.send_json_auto_id(anfrage | {"basis": e1["entwurf"], "mit_netz": False})
    r = (await client.receive_json())["result"]
    assert "## Entwurf (dein letzter Vorschlag" in r["anfrage"] and "sofa_belegt" not in r["anfrage"]
    kante = next(
        k for k, v in hass.data["homebrain_ki"][0].her.items() if v == "sofa_belegt" and k.startswith("h")
    )
    antwort = {"aendern": [{"art": "hinweis", "id": kante, "felder": {"punkte": -1}}]}
    await client.send_json_auto_id({"type": "homebrain/ki/antwort", "text": json.dumps(antwort)})
    e2 = (await client.receive_json())["result"]
    assert [(a["aktion"], a["id"]) for a in e2["aenderungen"]] == [("aendern", "sofa_belegt")]
    assert e2["entwurf"]["hinweise"][-1]["punkte"] == -1
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    assert len((await client.receive_json())["result"]["hinweise"]) == 2  # das geltende Netz ist unberührt

    await client.send_json_auto_id(anfrage | {"basis": {"fragen": [{"id": "x"}], "hinweise": [{"id": "y"}]}})
    assert (await client.receive_json())["error"]["code"] == "ungueltig"

    # Runde 3: Ein Entwurf MIT Fehlern bleibt Grundlage. Die KI bekommt ihn samt Fehlerliste.
    antwort = {
        "hinzufuegen": {
            "hinweise": [{"id": "h_falsch", "frage": "f99", "quelle": "merkmal.m77", "punkte": 2}]
        }
    }
    await client.send_json_auto_id({"type": "homebrain/ki/antwort", "text": json.dumps(antwort)})
    e3 = (await client.receive_json())["result"]
    assert e3["entwurf"] and any("f99" in f for f in e3["fehler"])
    await client.send_json_auto_id(anfrage | {"basis": e3["entwurf"]})
    r = (await client.receive_json())["result"]
    assert "## Fehler im Entwurf" in r["anfrage"] and "gibt es nicht" in r["anfrage"]
    for wort in GEHEIM:
        assert wort not in r["anfrage"], wort
    kante = next(k for k, v in hass.data["homebrain_ki"][0].her.items() if v == "h_falsch")
    await client.send_json_auto_id(
        {
            "type": "homebrain/ki/antwort",
            "text": json.dumps({"entfernen": [{"art": "hinweise", "id": kante}]}),
        }
    )
    e4 = (await client.receive_json())["result"]
    assert e4["fehler"] == [] and all(h["id"] != "h_falsch" for h in e4["entwurf"]["hinweise"])


async def test_eigene_woerter_fuer_die_bezeichnung(hass, setup, hass_ws_client, monkeypatch):
    await _bereit(hass, setup, monkeypatch)
    hass.states.async_set("binary_sensor.leseecke", "on", {"friendly_name": "Leseecke Erika"})
    client = await hass_ws_client(hass)

    async def bezeichnet() -> dict:
        await client.send_json_auto_id({"type": "homebrain/ki/anfrage", "ziel": "Liest jemand?"})
        r = (await client.receive_json())["result"]
        return next(z for z in r["legende"] if z["klartext"] == "binary_sensor.leseecke")

    z = await bezeichnet()
    assert z["bezeichnung"] == "p01" and z["weggelassen"] == ["leseecke"]
    await client.send_json_auto_id({"type": "homebrain/ki/woerter", "woerter": ["Leseecke"]})
    assert (await client.receive_json())["result"]["woerter"] == ["leseecke"]
    z = await bezeichnet()
    assert z["bezeichnung"] == "leseecke p01" and z["weggelassen"] == []


async def test_gewoehnliche_woerter_bleiben_im_eigenen_text(hass, setup, hass_ws_client):
    """Eine Kennung wie „nachts“ darf den Satz des Bewohners nicht zerlegen."""
    rw = persoenliches_regelwerk()
    rw["merkmale"].append(
        {"id": "nachts", "name": "Nachtzeit", "art": "uhrzeit", "von": "22:00", "bis": "06:00"}
    )
    await setup(rw)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {
            "type": "homebrain/ki/anfrage",
            "ziel": "Nachts stimmt das nicht, siehe erika_tuer.",
            "vorschlaege": ["schluss.waldi_ort", "merkmal.nachts", "schluss.gibt_es_nicht"],
            "dialog": [{"rolle": "ki", "text": "Vorgeschlagen: geändert merkmal nachts."}],
        }
    )
    text = (await client.receive_json())["result"]["anfrage"]
    # eine andere Antwort und ein Merkmal als Messgröße: Knoten bauen aufeinander auf
    assert "Nachts stimmt das nicht, siehe m01. [schlägt als Messpunkt vor: schluss.o01, merkmal.m02]" in text
    assert "Du: Vorgeschlagen: geändert merkmal m02." in text


def test_voraussetzung_geht_nur_umgeschluesselt_hinaus():
    daten = {
        "fragen": [
            {"id": "erika_daheim", "name": "Erika daheim"},
            {"id": "erika_im_bett", "name": "Erika im Bett"},
        ],
        "hinweise": [
            {
                "id": "h_bett",
                "frage": "erika_im_bett",
                "name": "Bett Erika",
                "quelle": "binary_sensor.bett_erika",
                "punkte": 3,
                "nur_wenn": [{"name": "Erika ist daheim", "quelle": "schluss.erika_daheim"}],
            }
        ],
    }
    s = Schluessel()
    aus = regelwerk_anonym(s, Regelwerk.from_dict(daten).to_dict())
    text = json.dumps(aus, ensure_ascii=False).lower()
    assert "erika" not in text and "nur_wenn" in text
    nw = aus["hinweise"][0]["nur_wenn"][0]
    assert nw["quelle"] == "schluss." + s.hin["erika_daheim"] and nw["name"] == "ist daheim"
    assert s.zurueck(aus)["hinweise"][0]["nur_wenn"][0]["quelle"] == "schluss.erika_daheim"


def test_netz_fuer_die_ki_mit_harmlosen_namen_und_knapp():
    """Die KI muss wissen, was ein Knoten bedeutet: harmlose Wörter statt leerer Namen, ohne Vorgabewerte."""
    echt = Regelwerk.from_dict(persoenliches_regelwerk()).to_dict()
    s_ = Schluessel()
    orte = {"Kinderzimmer": s_.gib("kinderzimmer", "r"), "Erika": s_.gib("person:Erika", "p")}
    netz = regelwerk_anonym(s_, echt, orte, (), knapp=True)
    _ohne_geheimes(netz)
    assert netz["fragen"][0]["name"] == "p01 schläft" and "beschreibung" not in netz["fragen"][0]
    assert netz["merkmale"][0]["name"] == "p01 tür war offen"
    kante = netz["hinweise"][0]
    assert "aktiv" not in kante and "lernbar" not in kante and kante["punkte"] == 2  # Vorgaben fehlen
    assert "seit_mindestens_s" not in kante["bedingung"] and kante["bedingung"]["art"]
    # Der Rückweg bleibt: Aus dem knappen Netz wird wieder ein gültiges Regelwerk mit echten Kennungen
    zurueck = Regelwerk.from_dict(s_.zurueck(netz))
    assert zurueck.validate() == [] and zurueck.fragen[0].id == "erika_schlaeft"
    assert fehler_anonym(s_, ["Hinweis 'erika_handy': Frage 'erika_wacht' gibt es nicht"]) == [
        "Hinweis 'h01': Frage 's02' gibt es nicht"
    ]


def test_abgeschnittene_antwort_wird_gerettet():
    """Zu lange Antworten schneidet der Dienst ab: Der vollständige Anfang zählt trotzdem."""
    ganz = {
        "erklaerung": 'Eine Kante mit } und " im Text.',
        "hinzufuegen": {
            "hinweise": [
                {"id": "a1", "frage": "f01", "quelle": "merkmal.m01", "punkte": 1},
                {"id": "a2", "frage": "f01", "quelle": "merkmal.m01", "punkte": 2, "gruppe": "x"},
            ]
        },
    }
    zaun = "`" * 3
    text = zaun + "json\n" + json.dumps(ganz, ensure_ascii=False)
    assert lies_antwort_genau(text + "\n" + zaun) == (ganz, False)
    halb, abgeschnitten = lies_antwort_genau(text[: text.index('"a2"') + 20])
    assert abgeschnitten and [h["id"] for h in halb["hinzufuegen"]["hinweise"]] == ["a1"]
    assert halb["erklaerung"] == ganz["erklaerung"]
    kaputte = (("", "leere"), ("Das kann ich nicht.", "Text statt"), ('{"erklaerung": "ab', "bricht"))
    for kaputt, wort in kaputte:
        try:
            lies_antwort_genau(kaputt)
        except AntwortFehler as err:
            assert wort in str(err)
            continue
        raise AssertionError(kaputt)
    echt = Regelwerk.from_dict(persoenliches_regelwerk()).to_dict()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    e = baue_entwurf(echt, halb, s_, abgeschnitten=True)
    assert e["abgeschnitten"] and e["fehler"] == [] and e["entwurf"]["hinweise"][-1]["id"] == "a1"


def test_entwurf_nimmt_was_geht_und_verzeiht_kleinigkeiten():
    """Was die KI oft falsch macht, soll kein Fehler sein; echte Fehler treffen nur den einen Baustein."""
    echt = Regelwerk.from_dict(persoenliches_regelwerk()).to_dict()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    M01 = "merkmal.m01"
    antwort = {
        "hinzufuegen": {
            "fragen": [{"id": "f01", "name": "schläft", "startwert": -2}],  # gibt es schon: ändern
            "hinweise": [
                {"id": "gut", "frage": "f01", "quelle": "merkmal.m01", "punkte": 1},
                {"id": "ohne_frage", "quelle": "merkmal.m01", "punkte": 1},  # Pflichtfeld fehlt
            ],
        },
        "aendern": [
            {"art": "Hinweise", "id": "h01", "punkte": 1.5},  # Listenname, Felder ohne „felder“
            {
                "art": "hinweis",
                "id": "neu_per_aendern",
                "felder": {"frage": "f01", "quelle": M01, "punkte": 1},
            },
        ],
    }
    e = baue_entwurf(echt, antwort, s_)
    assert [(a["aktion"], a["id"]) for a in e["aenderungen"]] == [
        ("aendern", "erika_schlaeft"),
        ("hinzufuegen", "gut"),
        ("aendern", "erika_handy"),
        ("hinzufuegen", "neu_per_aendern"),
    ]
    assert len(e["fehler"]) == 1 and "ohne_frage" in e["fehler"][0] and "frage" in e["fehler"][0]
    neu = Regelwerk.from_dict(e["entwurf"])
    assert neu.validate() == []
    assert neu.fragen[0].name == "Erika schläft" and neu.fragen[0].startwert == -2  # Name bleibt
    assert {h.id: h.punkte for h in neu.hinweise}["erika_handy"] == 1.5
    # Als Liste mit „art“ statt nach Listen geordnet
    e = baue_entwurf(echt, {"hinzufuegen": [{"art": "hinweis", **antwort["hinzufuegen"]["hinweise"][0]}]}, s_)
    assert e["fehler"] == [] and [a["id"] for a in e["aenderungen"]] == ["gut"]


def test_anfrage_nennt_fehler_im_entwurf():
    netz, fehler = {"fragen": []}, ["Hinweis 'h01': kaputt"]
    text = baue_anfrage("Ziel", [], [], {}, netz, ist_entwurf=True, entwurf_fehler=fehler)
    assert "## Fehler im Entwurf" in text and "- Hinweis 'h01': kaputt" in text
    assert "## Fehler im Entwurf" not in baue_anfrage("Ziel", [], [], {}, netz, entwurf_fehler=fehler)


async def test_unlesbare_antwort_einmal_nachfassen(hass, setup, hass_ws_client, monkeypatch):
    """Leere oder abgebrochene Antwort: einmal von selbst nachfassen, sonst erklären, was hilft."""
    from homeassistant.core import SupportsResponse

    await _bereit(hass, setup, monkeypatch)
    antworten = ["", json.dumps({"rueckfrage": "Welcher Raum?"}), '{"erklaerung": "ab', "Tut mir leid."]
    gesehen: list[str] = []

    async def dienst(call):
        gesehen.append(call.data["instructions"])
        return {"data": antworten[len(gesehen) - 1]}

    hass.services.async_register("ai_task", "generate_data", dienst, supports_response=SupportsResponse.ONLY)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/ki/senden", "ziel": "Schläft jemand?"})
    r = await client.receive_json()
    assert r["success"] and r["result"]["rueckfrage"] == "Welcher Raum?"
    assert len(gesehen) == 2 and "Deine letzte Antwort war nicht lesbar" in gesehen[1]
    await client.send_json_auto_id({"type": "homebrain/ki/senden", "ziel": "Schläft jemand?"})
    r = await client.receive_json()
    assert r["error"]["code"] == "ungueltig" and "Maximum tokens" in r["error"]["message"]
    assert len(gesehen) == 4


async def test_neue_frage_mit_der_ki_einbauen(hass, setup, hass_ws_client, monkeypatch):
    """0.10: Eine eben angelegte Frage baut die KI aus und fügt sie ins Netz ein; Namen bleiben im Haus."""
    await _bereit(hass, setup, monkeypatch)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    rw = (await client.receive_json())["result"]
    alt_fragen = [f["id"] for f in rw["fragen"]]
    rw["fragen"].append(
        {"id": "erika_liest", "name": "Erika liest im Kinderzimmer", "beschreibung": "Erika liest abends"}
    )
    anfrage = {
        "type": "homebrain/ki/anfrage",
        "ziel": "Neue Frage „Erika liest im Kinderzimmer“: Erika liest abends im Bett.",
        "basis": rw,
        "fokus": "erika_liest",
        "mit_netz": False,
    }
    await client.send_json_auto_id(anfrage)
    r = await client.receive_json()
    assert r["success"], r
    text = r["result"]["anfrage"]
    for wort in GEHEIM:
        assert wort not in text, wort
    assert "## Neuer Knoten" in text and "## Entwurf" in text  # mit Netz, auch wenn mit_netz aus ist
    fokus = text.split("## Neuer Knoten\nDer Bewohner hat den Knoten ")[1].split(" ")[0]
    assert fokus.startswith("f") and f'"id":"{fokus}"' in text
    radar = next(
        z["schluessel"] for z in r["result"]["legende"] if z["klartext"] == "binary_sensor.radar_kinderzimmer"
    )
    andere = next(z for z in text.split('"') if z.startswith("f") and z != fokus and len(z) == 3)
    antwort = {
        "erklaerung": f"{fokus} schließt aus dem Radar und hilft {andere}.",
        "aendern": [{"art": "frage", "id": fokus, "felder": {"name": "lesen", "startwert": -1}}],
        "hinzufuegen": {
            "hinweise": [
                {"id": "liest_radar", "frage": fokus, "quelle": radar, "punkte": 2, "punkte_nein": -2},
                {"id": "nutzt_lesen", "frage": andere, "quelle": f"schluss.{fokus}", "punkte": 1},
            ]
        },
    }
    await client.send_json_auto_id({"type": "homebrain/ki/antwort", "text": json.dumps(antwort)})
    e = (await client.receive_json())["result"]
    assert not e["fehler"], e["fehler"]
    neu = next(f for f in e["entwurf"]["fragen"] if f["id"] == "erika_liest")
    assert neu["name"] == "Erika liest im Kinderzimmer" and neu["startwert"] == -1  # Name bleibt
    hinweise = {h["id"]: h for h in e["entwurf"]["hinweise"]}
    assert hinweise["liest_radar"]["quelle"] == "binary_sensor.radar_kinderzimmer"
    assert hinweise["nutzt_lesen"]["quelle"] == "schluss.erika_liest"
    assert hinweise["nutzt_lesen"]["frage"] in alt_fragen
    assert "„Erika liest im Kinderzimmer“" in e["erklaerung"]

    # Probe-Rechnung über die Vergangenheit: Der neue Knoten erscheint als neu
    await client.send_json_auto_id({"type": "homebrain/nachrechnen", "tage": 1, "regelwerk": e["entwurf"]})
    v = (await client.receive_json())["result"]["vergleich"]
    assert v["erika_liest"]["alt"] is None and v["erika_liest"]["neu"] is not None

    # Gespeichert ist nichts
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    assert "erika_liest" not in [f["id"] for f in (await client.receive_json())["result"]["fragen"]]

    await client.send_json_auto_id(anfrage | {"fokus": "gibt_es_nicht"})
    assert (await client.receive_json())["error"]["code"] == "ungueltig"


def test_anfrage_mit_fokus_nennt_den_neuen_knoten():
    text = baue_anfrage("Neue Frage", [], [], {}, {"fragen": [{"id": "f09"}]}, fokus="f09")
    assert "## Neuer Knoten\nDer Bewohner hat den Knoten f09 eben neu angelegt" in text
    assert "schluss.f09" in text


def test_neuer_eintrag_mit_vergebener_kennung_bekommt_eine_freie():
    """0.11.1: Nimmt die KI für etwas Neues einen Schlüssel, der schon einem Eintrag anderer Art gehört,
    entsteht keine doppelte Kennung mehr, an der sie sich im Kreis dreht."""
    echt = Regelwerk.from_dict(persoenliches_regelwerk()).to_dict()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    q_tuer = s_.hin["binary_sensor.tuer_kinderzimmer_erika"]
    ort = s_.hin["waldi_ort"]  # Schlüssel der Ortsfrage
    antwort = {
        "hinzufuegen": {
            "hinweise": [{"id": ort, "frage": s_.hin["erika_schlaeft"], "quelle": q_tuer, "punkte": 1}],
            "fragen": [{"id": s_.hin["erika_taste"], "name": "neu"}],  # Knoten: nicht still umbenennen
        }
    }
    e = baue_entwurf(echt, antwort, s_)
    neu = Regelwerk.from_dict(e["entwurf"])
    assert neu.validate() == []
    assert any(
        h.id == "ki_hinweis_1" and h.quelle == "binary_sensor.tuer_kinderzimmer_erika" for h in neu.hinweise
    )
    assert neu.ortsfrage("waldi_ort") is not None
    assert len(e["fehler"]) == 1 and "gehört schon einem anderen Eintrag" in e["fehler"][0]


def test_ort_hinweise_haben_eigene_schluessel():
    s_ = Schluessel()
    merke_regelwerk(s_, {"hinweise": [{"id": "a_b"}], "orthinweise": [{"id": "c_d"}]})
    assert s_.hin["a_b"] == "h01" and s_.hin["c_d"] == "l01"


def test_entwurf_gruppiert_neue_doppelte_kanten_und_zeigt_nur_eigene_warnungen():
    echt = radar_regelwerk()
    # Eine alte Doppelzählung, die die KI nicht berührt: gehört nicht in die Warnungen dieses Vorschlags
    echt["hinweise"].append(
        {"id": "radar_alt", "frage": "mensch_raum_a", "quelle": "binary_sensor.radar_a", "punkte": 1}
    )
    assert Regelwerk.from_dict(echt).warnungen()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    radar = s_.hin["binary_sensor.radar_a"]
    antwort = {
        "hinzufuegen": {
            "fragen": [{"id": "neu", "name": "Neu"}],
            "hinweise": [
                {"id": "neu_an", "frage": "neu", "quelle": radar, "punkte": 2},
                {"id": "neu_lange", "frage": "neu", "quelle": radar, "punkte": 1},
            ],
        },
    }
    e = baue_entwurf(echt, antwort, s_)
    assert e["fehler"] == []
    je = {h["id"]: h for h in e["entwurf"]["hinweise"]}
    assert je["neu_an"]["gruppe"] and je["neu_an"]["gruppe"] == je["neu_lange"]["gruppe"]
    assert "gruppe" not in je["radar_alt"]  # was die KI nicht angelegt hat, bleibt
    assert not any("zählt doppelt" in w for w in e["warnungen"])


def test_warnung_folgt_merkmalen_aber_nicht_schluessen():
    rw = radar_regelwerk()
    rw["merkmale"] = [{"id": "radar_lange", "name": "Radar lange an", "quelle": "binary_sensor.radar_a"}]
    rw["fragen"].append({"id": "zwei", "name": "Zwei"})
    rw["hinweise"] += [
        {"id": "ueber_merkmal", "frage": "zwei", "quelle": "merkmal.radar_lange", "punkte": 1},
        {"id": "direkt", "frage": "zwei", "quelle": "binary_sensor.radar_a", "punkte": 1},
        {"id": "ueber_schluss", "frage": "zwei", "quelle": "schluss.mensch_raum_a", "punkte": 1},
    ]
    w = Regelwerk.from_dict(rw).warnungen()
    assert any("'ueber_merkmal'" in x and "'direkt'" in x for x in w)
    assert not any("'ueber_schluss'" in x for x in w)


async def test_ki_bessert_fehler_selbst_nach(hass, setup, hass_ws_client, monkeypatch):
    """0.11.1: Hat ein Vorschlag Fehler, geht er mit genau diesen Fehlern noch einmal an die KI."""
    import re

    from homeassistant.core import SupportsResponse

    await _bereit(hass, setup, monkeypatch)
    gesehen: list[str] = []

    async def dienst(call):
        gesehen.append(call.data["instructions"])
        if len(gesehen) == 1:
            antwort = {
                "erklaerung": "Neue Frage mit einem Hinweis.",
                "hinzufuegen": {
                    "fragen": [{"id": "gaeste", "name": "Gäste da"}],
                    "hinweise": [{"id": "gaeste_radar", "frage": "gaeste", "quelle": "q777", "punkte": 2}],
                },
            }
        else:
            q = next(k for k in re.findall(r"\bq\d+\b", gesehen[-1]) if k != "q777")
            antwort = {
                "erklaerung": "Quelle berichtigt.",
                "hinzufuegen": {
                    "hinweise": [{"id": "gaeste_radar", "frage": "gaeste", "quelle": q, "punkte": 2}]
                },
            }
        return {"data": json.dumps(antwort)}

    hass.services.async_register("ai_task", "generate_data", dienst, supports_response=SupportsResponse.ONLY)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/ki/senden", "ziel": "Sind Gäste da?"})
    r = await client.receive_json()
    assert r["success"], r
    e = r["result"]
    assert len(gesehen) == 2 and "Behebe genau diese Fehler" in gesehen[1] and "q777" in gesehen[1]
    assert e["nachgebessert"] == 1 and e["fehler"] == []
    assert {(a["art"], a["id"]) for a in e["aenderungen"]} == {
        ("frage", "gaeste"),
        ("hinweis", "gaeste_radar"),
    }
    assert e["erklaerung"] == "Neue Frage mit einem Hinweis."  # die erste Erklärung bleibt
    for wort in GEHEIM:
        assert wort not in gesehen[1], wort


def test_aenderungen_stehen_in_klartext_da():
    """0.11.1: Unter dem Vorschlag steht, was eine Kante tut, nicht nur ihre Kennung."""
    from custom_components.homebrain.klartext import beschreibe, unterschied

    echt = radar_regelwerk()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    antwort = {
        "hinzufuegen": {
            "fragen": [{"id": "neu", "name": "Neu"}],
            "hinweise": [
                {
                    "id": "neu_radar",
                    "frage": "neu",
                    "quelle": s_.hin["binary_sensor.radar_a"],
                    "punkte": 3,
                    "nur_wenn": [
                        {"quelle": "schluss.mensch_raum_a", "bedingung": {"art": "zahl_unter", "wert": 40}}
                    ],
                }
            ],
        },
        "aendern": [{"art": "hinweis", "id": "radar_belegt", "felder": {"punkte": 1}}],
    }
    e = baue_entwurf(echt, antwort, s_, namen={"binary_sensor.radar_a": "Radar A"})
    text = {a["id"]: a["text"] for a in e["aenderungen"]}
    assert text["neu_radar"] == "„Radar A“ an → „Neu“: +3 Punkte, nur wenn „Mensch in Raum A“ unter 40 %"
    assert text["radar_belegt"].endswith("(Punkte 3 → 1)")
    assert text["neu"] == "Frage „Neu“"
    assert beschreibe(
        "orthinweis", {"quelle": "a.b", "ortsfrage": "o", "raum": "kueche", "punkte": -2}, {}
    ) == ("a.b an → „o“ ist kueche: -2 Punkte")
    assert unterschied({"gruppe": None}, {"gruppe": "g"}) == "Gruppe – → g"


def test_baustein_mit_kreis_wird_gleich_beim_einbauen_abgelehnt():
    """0.11.1: Ein Kreis wird nicht erst am Ende entdeckt; nur der Baustein, der ihn schlösse, fällt weg."""
    echt = radar_regelwerk()
    s_ = Schluessel()
    regelwerk_anonym(s_, echt)
    antwort = {
        "hinzufuegen": {
            "fragen": [{"id": "neu", "name": "Neu"}],
            "hinweise": [
                {"id": "neu_aus_a", "frage": "neu", "quelle": "schluss.mensch_raum_a", "punkte": 2},
                {"id": "a_aus_neu", "frage": "mensch_raum_a", "quelle": "schluss.neu", "punkte": 2},
            ],
        }
    }
    e = baue_entwurf(echt, antwort, s_)
    assert [a["id"] for a in e["aenderungen"]] == ["neu", "neu_aus_a"]
    assert (
        len(e["fehler"]) == 1
        and "a_aus_neu" in e["fehler"][0]
        and "würde einen Kreis bilden" in e["fehler"][0]
    )
    assert "→" in e["fehler"][0]
    assert Regelwerk.from_dict(e["entwurf"]).validate() == []
