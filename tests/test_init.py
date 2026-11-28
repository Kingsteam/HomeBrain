"""HomeBrain in einer simulierten Home-Assistant-Instanz."""

from __future__ import annotations

from datetime import timedelta

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.homebrain.const import DOMAIN

from .conftest import beispiel_regelwerk

ENT = "binary_sensor.homebrain_mensch_raum_a"


async def _zustaende(hass, radar="off", tier="off", bett="off"):
    hass.states.async_set("binary_sensor.radar_a", radar)
    hass.states.async_set("binary_sensor.kamera_a_tier", tier)
    hass.states.async_set("input_boolean.person_im_bett", bett)
    await hass.async_block_till_done()


async def test_ja_nein_mit_sicherheit_und_grund(hass, setup):
    await _zustaende(hass)
    await setup()
    st = hass.states.get(ENT)
    assert st is not None and st.state == "off"
    assert st.attributes["daten_ok"] is True
    assert st.attributes["sicherheit"] == 50  # 0 Punkte: unentschieden

    await _zustaende(hass, radar="on")
    st = hass.states.get(ENT)
    assert st.state == "on"
    assert st.attributes["wahrscheinlichkeit"] == 95
    assert "Radar belegt (+3)" in st.attributes["grund"]

    # Der Hund: Radar belegt, Kamera sieht ein Tier → -1 Punkte → Nein
    await _zustaende(hass, radar="on", tier="on")
    st = hass.states.get(ENT)
    assert st.state == "off"
    assert st.attributes["sicherheit"] == 73


async def test_quelle_nicht_verfuegbar_ist_weiss_nicht(hass, setup):
    regel = beispiel_regelwerk()
    regel["fragen"][0]["mindest_hinweise"] = 3
    hass.states.async_set("binary_sensor.radar_a", "on")
    hass.states.async_set("binary_sensor.kamera_a_tier", "unavailable")
    await setup(regel)
    st = hass.states.get(ENT)
    assert st.state == "off"  # Vorgabe ohne Daten
    assert st.attributes["daten_ok"] is False
    assert "nicht verfügbar" in st.attributes["grund"]


async def test_seit_mindestens(hass, setup, freezer: FrozenDateTimeFactory):
    await _zustaende(hass, radar="on")
    await setup()
    assert hass.states.get(ENT).state == "on"
    await _zustaende(hass, radar="on", bett="on")
    assert hass.states.get(ENT).state == "on"  # „im Bett“ zählt erst nach 60 s
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(ENT).state == "off"  # +3 -4 = -1


async def test_dienst_frage(hass, setup):
    await _zustaende(hass, radar="on")
    await setup()
    antwort = await hass.services.async_call(
        DOMAIN, "frage", {"frage": "mensch_raum_a"}, blocking=True, return_response=True
    )
    assert antwort["antwort"] is True
    assert antwort["sicherheit"] == 95
    assert "hinweise" not in antwort


async def test_websocket_regelwerk(hass, setup, hass_ws_client, hass_read_only_access_token):
    await _zustaende(hass)
    await setup()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    res = await client.receive_json()
    assert res["success"] and res["result"]["version"] == 1

    kaputt = beispiel_regelwerk()
    kaputt["hinweise"][0]["punkte"] = 50
    await client.send_json_auto_id({"type": "homebrain/regelwerk/pruefen", "regelwerk": kaputt})
    res = await client.receive_json()
    assert res["result"]["fehler"]

    await client.send_json_auto_id({"type": "homebrain/regelwerk/setzen", "regelwerk": kaputt})
    res = await client.receive_json()
    assert not res["success"] and res["error"]["code"] == "ungueltig"

    neu = beispiel_regelwerk()
    neu["fragen"][0]["name"] = "Mensch in Raum B"
    await client.send_json_auto_id({"type": "homebrain/regelwerk/setzen", "regelwerk": neu, "grund": "Test"})
    res = await client.receive_json()
    assert res["success"] and res["result"]["version"] == 2
    await hass.async_block_till_done()
    await client.send_json_auto_id({"type": "homebrain/regelwerk/get"})
    res = await client.receive_json()
    assert res["result"]["fragen"][0]["name"] == "Mensch in Raum B"

    # Ohne Admin darf man nicht speichern
    lese = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    await lese.send_json_auto_id({"type": "homebrain/regelwerk/setzen", "regelwerk": neu})
    res = await lese.receive_json()
    assert not res["success"] and res["error"]["code"] == "unauthorized"


async def test_inventar_und_warum(hass, setup, hass_ws_client):
    await _zustaende(hass, radar="on")
    await setup()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/inventar"})
    res = await client.receive_json()
    assert res["result"][0]["quellen"] == [
        "binary_sensor.kamera_a_tier",
        "binary_sensor.radar_a",
        "input_boolean.person_im_bett",
    ]
    await client.send_json_auto_id({"type": "homebrain/warum", "frage": "mensch_raum_a"})
    res = await client.receive_json()
    assert res["result"]["antwort"] is True


async def test_config_flow_eine_instanz(hass):
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    res = await hass.config_entries.flow.async_configure(res["flow_id"], {})
    assert res["type"] == "create_entry"
    res = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert res["type"] == "abort"


async def test_diagnose_nur_alle_5_minuten(hass, setup):
    await _zustaende(hass)
    await setup()
    kern = hass.config_entries.async_entries(DOMAIN)[0].runtime_data.kern
    vorher = hass.states.get("sensor.homebrain_rechenzeit").last_updated
    await _zustaende(hass, radar="on")
    assert hass.states.get("sensor.homebrain_rechenzeit").last_updated == vorher
    assert kern.rechenzeit_abholen() > 0
    assert kern.rechenzeit_abholen() == 0  # beim Abholen zurückgesetzt
