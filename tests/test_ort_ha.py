"""Ortsfragen in einer simulierten Home-Assistant-Instanz (alle Geräte simuliert)."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import State
from homeassistant.exceptions import ServiceValidationError
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, mock_restore_cache

from custom_components.homebrain.const import DOMAIN

from .conftest import beispiel_regelwerk

PERSON = "sensor.homebrain_person_raum"
TIER = "sensor.homebrain_tier_raum"


def regelwerk_mit_orten() -> dict:
    rw = beispiel_regelwerk()
    rw["raeume"] = [
        {"id": "raum_a", "name": "Raum A", "belegt": "binary_sensor.belegt_a", "nachbarn": ["raum_b"]},
        {"id": "raum_b", "name": "Raum B", "belegt": "binary_sensor.belegt_b", "nachbarn": ["raum_a"]},
    ]
    rw["ortsfragen"] = [
        {
            "id": "person_raum",
            "name": "Raum Person",
            "art": "person",
            "mindestdauer_s": 0,
            "weg": [
                {
                    "name": "Telefon weg",
                    "quelle": "device_tracker.telefon",
                    "bedingung": {"art": "zustand_nicht", "wert": "home"},
                }
            ],
        },
        {
            "id": "tier_raum",
            "name": "Raum Tier",
            "art": "tier",
            "mindestdauer_s": 0,
            "ausschluss": ["person_raum"],
            "ausschluss_ausser": [
                {
                    "name": "Besuch",
                    "quelle": "input_boolean.besuch",
                    "bedingung": {"art": "zustand_ist", "wert": "on"},
                }
            ],
        },
    ]
    rw["orthinweise"] = [
        {
            "id": "kamera_person_a",
            "ortsfrage": "person_raum",
            "raum": "raum_a",
            "name": "Kamera A sieht Person",
            "quelle": "binary_sensor.kamera_a_person",
            "bedingung": {"art": "zustand_ist", "wert": "on"},
            "punkte": 3,
        }
    ]
    return rw


async def _setze(hass, a="off", b="off", kamera="off", telefon="home", besuch="off", pa=None, pb=None):
    hass.states.async_set("binary_sensor.belegt_a", a, {"personen": pa if pa is not None else int(a == "on")})
    hass.states.async_set("binary_sensor.belegt_b", b, {"personen": pb if pb is not None else int(b == "on")})
    hass.states.async_set("binary_sensor.kamera_a_person", kamera)
    hass.states.async_set("device_tracker.telefon", telefon)
    hass.states.async_set("input_boolean.besuch", besuch)
    await hass.async_block_till_done()


async def test_person_und_tier_getrennt(hass, setup):
    await _setze(hass, a="on", b="on", kamera="on")
    await setup(regelwerk_mit_orten())
    p = hass.states.get(PERSON)
    t = hass.states.get(TIER)
    assert p.state == "raum_a"
    assert p.attributes["raum_name"] == "Raum A"
    assert "Kamera A sieht Person" in p.attributes["grund"]
    assert t.state == "raum_b"  # Ausschluss: in A ist die Person allein
    assert p.attributes["options"] == ["raum_a", "raum_b", "weg", "unbekannt"]


async def test_besuch_hebt_den_ausschluss_auf(hass, setup):
    await _setze(hass, a="on", b="off", kamera="on", besuch="on", pa=2)
    await setup(regelwerk_mit_orten())
    assert hass.states.get(TIER).state == "raum_a"


async def test_gedaechtnis_und_verblassen(hass, setup, freezer: FrozenDateTimeFactory):
    await _setze(hass, a="on")
    await setup(regelwerk_mit_orten())
    assert hass.states.get(PERSON).state == "raum_a"
    await _setze(hass, a="off")  # Radar sieht die schlafende Person nicht mehr
    assert hass.states.get(PERSON).state == "raum_a"
    assert hass.states.get(PERSON).attributes["zuletzt_gesehen"] == "raum_a"
    freezer.tick(timedelta(hours=3))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(PERSON).state == "unbekannt"


async def test_weg_und_zurueck(hass, setup):
    await _setze(hass, a="on")
    await setup(regelwerk_mit_orten())
    await _setze(hass, a="off", telefon="not_home")
    st = hass.states.get(PERSON)
    assert st.state == "weg" and st.attributes["grund"] == "Telefon weg"
    await _setze(hass, b="on")
    assert hass.states.get(PERSON).state == "raum_b"


async def test_ort_melden_lernt_und_zaehlt(hass, setup, hass_ws_client):
    await _setze(hass, a="on", b="on", kamera="on")
    await setup(regelwerk_mit_orten())
    antwort = await hass.services.async_call(
        DOMAIN,
        "ort_melden",
        {"ortsfrage": "tier_raum", "raum": "raum_b"},
        blocking=True,
        return_response=True,
    )
    assert antwort["vermutung"] == "raum_b" and antwort["richtig"] == "raum_b"
    await hass.services.async_call(
        DOMAIN, "ort_melden", {"ortsfrage": "person_raum", "raum": "raum_b"}, blocking=True
    )
    p = hass.states.get(PERSON)
    assert p.state == "raum_b"  # Bestätigung wiegt mehr als die Kamera
    assert p.attributes["rueckmeldungen"] == 1 and p.attributes["treffer"] == 0
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/rueckmeldungen"})
    res = await client.receive_json()
    assert [r["ortsfrage"] for r in res["result"]] == ["tier_raum", "person_raum"]


async def test_ort_melden_unbekannt(hass, setup):
    await _setze(hass)
    await setup(regelwerk_mit_orten())
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "ort_melden", {"ortsfrage": "person_raum", "raum": "keller"}, blocking=True
        )


async def test_nach_neustart_gilt_der_letzte_raum(hass, setup):
    mock_restore_cache(hass, [State(PERSON, "raum_b")])
    await _setze(hass)  # nichts belegt
    await setup(regelwerk_mit_orten())
    assert hass.states.get(PERSON).state == "raum_b"


async def test_frage_dienst_und_inventar_kennen_ortsfragen(hass, setup, hass_ws_client):
    await _setze(hass, a="on")
    await setup(regelwerk_mit_orten())
    antwort = await hass.services.async_call(
        DOMAIN, "frage", {"frage": "person_raum"}, blocking=True, return_response=True
    )
    assert antwort["antwort"] == "raum_a"
    client = await hass_ws_client(hass)
    await client.send_json_auto_id(
        {"type": "homebrain/regelwerk/pruefen", "regelwerk": regelwerk_mit_orten()}
    )
    res = await client.receive_json()
    assert res["result"]["fehler"] == []
    # nur die Quellen der Beispiel-Frage sind hier nicht gesetzt
    assert res["result"]["unbekannte_quellen"] == [
        "binary_sensor.kamera_a_tier",
        "binary_sensor.radar_a",
        "input_boolean.person_im_bett",
    ]
    await client.send_json_auto_id({"type": "homebrain/inventar"})
    res = await client.receive_json()
    assert {i["frage"] for i in res["result"]} == {"mensch_raum_a", "person_raum", "tier_raum"}


async def test_raumwechsel_zieht_das_gedaechtnis_mit(hass, setup):
    rw = regelwerk_mit_orten()
    rw["raumwechsel"] = ["event.raumwechsel"]
    hass.states.async_set(
        "event.raumwechsel", "2026-01-01T10:00:00+00:00", {"von_id": "raum_x", "nach_id": "raum_a"}
    )
    await _setze(hass, a="on")
    await setup(rw)
    assert hass.states.get(PERSON).state == "raum_a"
    # Person geht nach B; das Radar in A hängt noch nach, B meldet noch nichts
    hass.states.async_set(
        "event.raumwechsel", "2026-01-01T10:05:00+00:00", {"von_id": "raum_a", "nach_id": "raum_b"}
    )
    await hass.async_block_till_done()
    await _setze(hass, a="off", b="off")
    st = hass.states.get(PERSON)
    assert st.state == "raum_b"
    assert st.attributes["zuletzt_gesehen"] == "raum_b"


async def test_hinweis_mit_zusatzbedingung(hass, setup):
    """Belegung in B zählt fürs Tier nur, solange die Person im Bett liegt."""
    rw = regelwerk_mit_orten()
    rw["orthinweise"].append(
        {
            "id": "b_belegt_waehrend_bett",
            "ortsfrage": "tier_raum",
            "raum": "raum_b",
            "name": "B belegt, Person im Bett",
            "quelle": "binary_sensor.belegt_b",
            "bedingung": {"art": "zustand_ist", "wert": "on"},
            "auch": [
                {
                    "name": "Bett",
                    "quelle": "input_boolean.bett",
                    "bedingung": {"art": "zustand_ist", "wert": "on"},
                }
            ],
            "punkte": 3,
        }
    )
    hass.states.async_set("input_boolean.bett", "off")
    await _setze(hass, a="on", b="on", kamera="on")
    await setup(rw)
    assert "B belegt, Person im Bett" not in hass.states.get(TIER).attributes["grund"]
    hass.states.async_set("input_boolean.bett", "on")
    await hass.async_block_till_done()
    st = hass.states.get(TIER)
    assert st.state == "raum_b" and "B belegt, Person im Bett" in st.attributes["grund"]
