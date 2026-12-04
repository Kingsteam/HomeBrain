"""0.5: Schlussnetz – Merkmale, Schlüsse als Quelle, gewichtete Kanten, Gruppen.

Alle Geräte simuliert, keine Hausdaten.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.homebrain.engine import kantenbeitrag, staerkste_je_gruppe
from custom_components.homebrain.netz import MerkmalStand
from custom_components.homebrain.regelwerk import Merkmal, Regelwerk

from .test_ort_ha import TIER, _setze, regelwerk_mit_orten

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def s(sekunden: float) -> datetime:
    return T0 + timedelta(seconds=sekunden)


# --- Kanten und Gruppen ---------------------------------------------------------


def test_kantengewicht_anteilig_nach_deutlichkeit():
    assert kantenbeitrag(1.0, 4, -2) == 4
    assert kantenbeitrag(0.0, 4, -2) == -2
    assert kantenbeitrag(0.5, 4, -2) == 0
    assert kantenbeitrag(0.75, 4, -2) == 2  # halb so deutlich → halbes Gewicht
    assert kantenbeitrag(None, 4, -2) == 0  # weiß nicht zählt nie


def test_gruppe_zaehlt_nur_den_staerksten():
    assert staerkste_je_gruppe([("radar", 3), ("radar", 2), (None, 1), ("radar", -1)]) == [
        True,
        False,
        True,
        False,
    ]


# --- Merkmale (rein) ------------------------------------------------------------


def test_merkmal_nachwirkung():
    m = MerkmalStand(Merkmal("tuer", "Tür kürzlich offen", quelle="binary_sensor.tuer", nachwirkung_s=120))
    assert m.rechne([True], s(0)) is None and m.wert is True
    warten = m.rechne([False], s(10))
    assert m.wert is True and warten == 120
    m.rechne([False], s(100))
    assert m.wert is True
    m.rechne([False], s(131))
    assert m.wert is False


def test_merkmal_mindestens_im_zeitfenster():
    m = MerkmalStand(
        Merkmal("aufbruch", "Aufbruch", art="mindestens", anzahl=2, innerhalb_s=180, teile=[None] * 3)  # type: ignore[list-item]
    )
    m.rechne([True, False, False], s(0))
    assert m.wert is False
    m.rechne([False, True, False], s(60))  # erster Teil wirkt noch nach
    assert m.wert is True
    m.rechne([False, False, False], s(400))
    assert m.wert is False
    m.rechne([None, None, False], s(500))
    assert m.wert is None  # könnte noch reichen: weiß nicht


def test_merkmal_zaehler():
    m = MerkmalStand(Merkmal("unruhe", "Unruhe", art="zaehler", quelle="x.y", anzahl=3, innerhalb_s=600))
    m.rechne([True], s(-5))  # erster Wert nach dem Start: kein Ereignis
    assert len(m.spuren[0].anstiege) == 0
    for t, wert in [(0, False), (5, True), (10, False), (20, True), (30, False)]:
        m.rechne([wert], s(t))
    assert m.wert is False
    m.rechne([True], s(40))
    assert m.wert is True
    m.rechne([True], s(700))  # die ersten beiden sind aus dem Fenster
    assert m.wert is False


# --- Regelwerk -------------------------------------------------------------------


def _netz(**extra) -> dict:
    rw = {
        "fragen": [
            {"id": "aufbruch", "name": "Aufbruch", "startwert": -2},
            {"id": "draussen", "name": "Draußen", "startwert": 0},
        ],
        "merkmale": [
            {
                "id": "tuer_kuerzlich",
                "name": "Tür kürzlich offen",
                "quelle": "binary_sensor.tuer",
                "nachwirkung_s": 120,
            }
        ],
        "hinweise": [
            {"id": "h_tuer", "frage": "aufbruch", "quelle": "merkmal.tuer_kuerzlich", "punkte": 4},
            {
                "id": "h_kette",
                "frage": "draussen",
                "name": "Aufbruch erkannt",
                "quelle": "schluss.aufbruch",
                "punkte": 4,
                "punkte_nein": -2,
            },
        ],
    }
    rw.update(extra)
    return rw


def test_netz_gueltig_und_reihenfolge():
    rw = Regelwerk.from_dict(_netz())
    assert rw.validate() == []
    ordnung, fehler = rw.reihenfolge()
    assert not fehler
    assert ordnung.index(("merkmal", "tuer_kuerzlich")) < ordnung.index(("frage", "aufbruch"))
    assert ordnung.index(("frage", "aufbruch")) < ordnung.index(("frage", "draussen"))
    assert rw.quellen() == {"binary_sensor.tuer"}  # Verweise sind keine Entitäten


def test_kreis_wird_abgelehnt():
    daten = _netz()
    daten["hinweise"].append(
        {"id": "h_zurueck", "frage": "aufbruch", "quelle": "schluss.draussen", "punkte": 1}
    )
    fehler = Regelwerk.from_dict(daten).validate()
    assert any("Kreis" in f for f in fehler)
    # Der genaue Weg steht in der Meldung, damit man weiß, welche Verbindung weg muss
    kreis = next(f for f in fehler if "Kreis" in f)
    assert "frage aufbruch → frage draussen → frage aufbruch" in kreis or (
        "frage draussen → frage aufbruch → frage draussen" in kreis
    )


def test_falsche_verweise():
    daten = _netz()
    daten["hinweise"] += [
        {"id": "h_a", "frage": "aufbruch", "quelle": "merkmal.gibts_nicht", "punkte": 1},
        {"id": "h_b", "frage": "aufbruch", "quelle": "schluss.gibts_nicht", "punkte": 1},
        {
            "id": "h_c",
            "frage": "aufbruch",
            "quelle": "merkmal.tuer_kuerzlich",
            "bedingung": {"art": "zustand_ist", "wert": "on", "seit_mindestens_s": 5},
            "punkte": 1,
        },
    ]
    fehler = Regelwerk.from_dict(daten).validate()
    assert any("Merkmal 'gibts_nicht'" in f for f in fehler)
    assert any("Schluss 'gibts_nicht'" in f for f in fehler)
    assert any("seit_mindestens_s gilt nur" in f for f in fehler)


def test_merkmal_mindestens_braucht_teile():
    daten = _netz(merkmale=[{"id": "m_leer", "name": "leer", "art": "mindestens", "anzahl": 2}])
    daten["hinweise"] = []
    assert any("braucht Teile" in f for f in Regelwerk.from_dict(daten).validate())


# --- simulierte Home-Assistant-Instanz ---------------------------------------------


async def test_kette_merkmal_frage_frage(hass, setup, freezer: FrozenDateTimeFactory):
    hass.states.async_set("binary_sensor.tuer", "off")
    await setup(_netz())
    assert hass.states.get("binary_sensor.homebrain_aufbruch").state == "off"
    draussen = hass.states.get("binary_sensor.homebrain_draussen")
    # „aufbruch“ ist nur wegen seiner Grundannahme unwahrscheinlich: das gibt er nicht weiter
    assert draussen.state == "off" and draussen.attributes["wahrscheinlichkeit"] == 50

    hass.states.async_set("binary_sensor.tuer", "on")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_aufbruch").state == "on"
    assert hass.states.get("binary_sensor.homebrain_draussen").state == "on"

    # Tür wieder zu: das Merkmal wirkt 2 Minuten nach, dann kippt die ganze Kette
    hass.states.async_set("binary_sensor.tuer", "off")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_draussen").state == "on"
    freezer.tick(timedelta(seconds=125))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_aufbruch").state == "off"
    # „draussen“ hat jetzt keinen Beweis mehr (50 %) und bleibt wegen der Hysterese bei Ja
    draussen = hass.states.get("binary_sensor.homebrain_draussen")
    assert draussen.attributes["wahrscheinlichkeit"] == 50 and draussen.state == "on"


async def test_gruppe_in_der_frage(hass, setup):
    daten = {
        "fragen": [{"id": "mensch_da", "name": "Mensch da", "startwert": -4}],
        "hinweise": [
            {
                "id": "radar",
                "frage": "mensch_da",
                "quelle": "binary_sensor.radar",
                "punkte": 3,
                "gruppe": "raum",
            },
            {"id": "pir", "frage": "mensch_da", "quelle": "binary_sensor.pir", "punkte": 3, "gruppe": "raum"},
        ],
    }
    hass.states.async_set("binary_sensor.radar", "on")
    hass.states.async_set("binary_sensor.pir", "on")
    await setup(daten)
    # ohne Gruppe wären es -4 + 6 = +2 (Ja); mit Gruppe -4 + 3 = -1 (Nein)
    assert hass.states.get("binary_sensor.homebrain_mensch_da").state == "off"


async def test_frage_nutzt_ortsfrage_und_merkmal_im_ort(hass, setup):
    rw = regelwerk_mit_orten()
    rw["merkmale"] = [{"id": "tracker_fern", "name": "Tracker fern", "quelle": "device_tracker.tier",
                       "bedingung": {"art": "zustand_nicht", "wert": "home"}}]  # fmt: skip
    rw["ortsfragen"][1]["weg"] = [{"name": "Tracker fern", "quelle": "merkmal.tracker_fern", "punkte": 3}]
    rw["fragen"].append({"id": "tier_in_b", "name": "Tier in B", "startwert": -1})
    rw["hinweise"].append(
        {
            "id": "h_ort",
            "frage": "tier_in_b",
            "quelle": "schluss.tier_raum",
            "bedingung": {"art": "zustand_ist", "wert": "raum_b"},
            "punkte": 5,
        }
    )
    hass.states.async_set("device_tracker.tier", "home")
    await _setze(hass, a="off", b="on", pb=2)  # Person und Tier in B
    await setup(rw)
    assert hass.states.get(TIER).state == "raum_b"
    assert hass.states.get("binary_sensor.homebrain_tier_in_b").state == "on"
    # Tracker fern, Raum B leer: „weg“ gewinnt, die Folgefrage kippt mit
    hass.states.async_set("device_tracker.tier", "not_home")
    await _setze(hass, a="off", b="off", pb=0)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_tier_in_b").state == "off"


def test_nachwirkung_auch_wenn_quelle_verschwindet():
    m = MerkmalStand(Merkmal("tuer", "Tür", quelle="binary_sensor.tuer", nachwirkung_s=60))
    m.rechne([True], s(0))
    m.rechne([None], s(30))  # Funkloch: wirkt ab jetzt noch 60 s nach
    assert m.wert is True
    m.rechne([None], s(95))
    assert m.wert is None


def test_kreis_ueber_eigene_entitaet():
    daten = _netz()
    eigen = "binary_sensor.homebrain_draussen"
    zurueck = {"id": "h_zurueck", "frage": "aufbruch", "quelle": eigen, "punkte": 1}
    daten["hinweise"].append(zurueck)
    assert any("Kreis" in f for f in Regelwerk.from_dict(daten).validate())


def test_warnung_doppelzaehlung():
    daten = _netz()
    daten["hinweise"] += [
        {"id": "h_tuer_direkt", "frage": "draussen", "quelle": "binary_sensor.tuer", "punkte": 1},
        {"id": "h_tuer_a", "frage": "aufbruch", "quelle": "binary_sensor.tuer", "punkte": 1},
    ]
    rw = Regelwerk.from_dict(daten)
    assert rw.validate() == []
    w = rw.warnungen()
    # draussen: direkt die Tür und der Schluss „aufbruch“: Ein Schluss ist eine eigene Beobachtung,
    # was unter ihm liegt, wird nicht verfolgt (sonst meldet ein großes Netz Hunderte Paare)
    assert not any("'h_kette'" in x for x in w)
    # aufbruch: Merkmal und direkte Kante beruhen auf derselben Tür
    assert any("'h_tuer'" in x and "'h_tuer_a'" in x for x in w)
    # gemeinsame Gruppe: keine Warnung mehr
    daten["hinweise"][0]["gruppe"] = daten["hinweise"][-1]["gruppe"] = "tuer"
    assert not any("'h_tuer'" in x and "'h_tuer_a'" in x for x in Regelwerk.from_dict(daten).warnungen())


def test_keine_warnung_wenn_kanten_nie_zugleich_zaehlen():
    daten = _netz()
    daten["hinweise"] += [
        {
            "id": "h_da",
            "frage": "draussen",
            "quelle": "device_tracker.tel",
            "punkte": -2,
            "bedingung": {"art": "zustand_ist", "wert": "home"},
        },
        {
            "id": "h_weg",
            "frage": "draussen",
            "quelle": "device_tracker.tel",
            "punkte": 2,
            "bedingung": {"art": "zustand_nicht", "wert": "home"},
        },
        {
            "id": "h_zaehl_a",
            "frage": "draussen",
            "quelle": "sensor.zahl",
            "punkte": 1,
            "bedingung": {"art": "zahl_ueber", "wert": 1},
            "nur_wenn": [{"quelle": "schluss.aufbruch", "bedingung": {"art": "zahl_unter", "wert": 40}}],
        },
        {
            "id": "h_zaehl_b",
            "frage": "draussen",
            "quelle": "sensor.zahl",
            "punkte": 1,
            "bedingung": {"art": "zahl_ueber", "wert": 2},
            "nur_wenn": [{"quelle": "schluss.aufbruch", "bedingung": {"art": "zahl_ueber", "wert": 60}}],
        },
        {
            "id": "h_zaehl_c",
            "frage": "draussen",
            "quelle": "sensor.zahl",
            "punkte": 1,
            "bedingung": {"art": "zahl_ueber", "wert": 3},
        },
    ]
    w = Regelwerk.from_dict(daten).warnungen()
    assert not any("'h_da'" in x and "'h_weg'" in x for x in w)
    assert not any("'h_zaehl_a'" in x and "'h_zaehl_b'" in x for x in w)
    assert any("'h_zaehl_a'" in x and "'h_zaehl_c'" in x for x in w)  # das zählt wirklich doppelt
