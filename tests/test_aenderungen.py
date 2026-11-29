"""Einzel-Änderungen, Verlauf und Rücknahme."""

from __future__ import annotations

import pytest

from custom_components.homebrain import aenderungen as ae

from .conftest import beispiel_regelwerk

ENT = "binary_sensor.homebrain_mensch_raum_a"


def test_aendern_und_zuruecknehmen_rein():
    rw = beispiel_regelwerk()
    neu, vorher, nachher = ae.aendern(rw, "hinweis", "radar_belegt", {"punkte": 5})
    assert vorher["punkte"] == 3 and nachher["punkte"] == 5
    assert rw["hinweise"][0]["punkte"] == 3  # Original unverändert
    zurueck, _, _ = ae.zuruecknehmen(
        neu, {"art": "hinweis", "id": "radar_belegt", "vorher": vorher, "nachher": nachher}
    )
    assert zurueck["hinweise"][0]["punkte"] == 3


def test_hinzufuegen_entfernen_rein():
    rw = beispiel_regelwerk()
    eintrag = {**rw["hinweise"][0], "id": "neu"}
    neu, _ = ae.hinzufuegen(rw, "hinweis", eintrag)
    with pytest.raises(ae.AenderungFehler):
        ae.hinzufuegen(neu, "hinweis", eintrag)
    weg, vorher = ae.entfernen(neu, "hinweis", "neu")
    assert vorher["id"] == "neu" and len(weg["hinweise"]) == 3
    wieder, _, _ = ae.zuruecknehmen(weg, {"art": "hinweis", "id": "neu", "vorher": vorher, "nachher": None})
    assert any(h["id"] == "neu" for h in wieder["hinweise"])


def test_fehler_rein():
    rw = beispiel_regelwerk()
    with pytest.raises(ae.AenderungFehler):
        ae.aendern(rw, "hinweis", "gibt_es_nicht", {"punkte": 1})
    with pytest.raises(ae.AenderungFehler):
        ae.aendern(rw, "hinweis", "radar_belegt", {"id": "anders"})
    with pytest.raises(ae.AenderungFehler):
        ae.aendern(rw, "fisch", "x", {})


async def _ws(client, **daten):
    await client.send_json_auto_id(daten)
    return await client.receive_json()


async def test_websocket_aendern_verlauf_zuruecknehmen(hass, setup, hass_ws_client):
    hass.states.async_set("binary_sensor.radar_a", "on")
    hass.states.async_set("binary_sensor.kamera_a_tier", "on")
    hass.states.async_set("input_boolean.person_im_bett", "off")
    await setup()
    assert hass.states.get(ENT).state == "off"  # +3 -4
    client = await hass_ws_client(hass)

    res = await _ws(
        client,
        type="homebrain/aendern",
        art="hinweis",
        eintrag_id="radar_belegt",
        felder={"punkte": 6},
        grund="Radar zuverlässiger",
    )
    assert res["success"] and res["result"] == {"version": 2, "nr": 1}
    await hass.async_block_till_done()
    assert hass.states.get(ENT).state == "on"  # +6 -4

    # ungültige Änderung wird abgelehnt und nicht gespeichert
    res = await _ws(
        client, type="homebrain/aendern", art="hinweis", eintrag_id="radar_belegt", felder={"punkte": 99}
    )
    assert not res["success"] and res["error"]["code"] == "ungueltig"

    res = await _ws(client, type="homebrain/verlauf")
    zeile = res["result"][0]
    assert zeile["nr"] == 1 and zeile["grund"] == "Radar zuverlässiger"
    assert zeile["vorher"]["punkte"] == 3 and zeile["nachher"]["punkte"] == 6

    res = await _ws(client, type="homebrain/zuruecknehmen", nr=1)
    assert res["success"] and res["result"]["nr"] == 2
    await hass.async_block_till_done()
    assert hass.states.get(ENT).state == "off"
    res = await _ws(client, type="homebrain/verlauf")
    assert res["result"][0]["zurueck_von"] == 1 and res["result"][0]["grund"] == "Rücknahme von Nr. 1"


async def test_websocket_entfernen_prueft_bezuege(hass, setup, hass_ws_client):
    await setup()
    client = await hass_ws_client(hass)
    # Frage entfernen, an der noch Hinweise hängen → abgelehnt
    res = await _ws(client, type="homebrain/entfernen", art="frage", eintrag_id="mensch_raum_a")
    assert not res["success"] and "gibt es nicht" in res["error"]["message"]
    res = await _ws(
        client, type="homebrain/entfernen", art="hinweis", eintrag_id="kamera_tier", grund="Kamera weg"
    )
    assert res["success"]
    await hass.async_block_till_done()
    res = await _ws(client, type="homebrain/regelwerk/get")
    assert [h["id"] for h in res["result"]["hinweise"]] == ["radar_belegt", "person_im_bett"]


async def test_websocket_setzen_ist_rueckgaengig_zu_machen(hass, setup, hass_ws_client):
    await setup()
    client = await hass_ws_client(hass)
    neu = beispiel_regelwerk()
    neu["fragen"][0]["name"] = "Ganz neu"
    res = await _ws(client, type="homebrain/regelwerk/setzen", regelwerk=neu)
    assert res["success"]
    await hass.async_block_till_done()
    res = await _ws(client, type="homebrain/verlauf")
    assert res["result"][0]["vorher"] == "(ganzes Regelwerk)"
    res = await _ws(client, type="homebrain/zuruecknehmen", nr=res["result"][0]["nr"])
    assert res["success"]
    await hass.async_block_till_done()
    res = await _ws(client, type="homebrain/regelwerk/get")
    assert res["result"]["fragen"][0]["name"] == "Mensch in Raum A"


async def test_nur_admin_darf_aendern(hass, setup, hass_ws_client, hass_read_only_access_token):
    await setup()
    lese = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    for daten in (
        {
            "type": "homebrain/aendern",
            "art": "hinweis",
            "eintrag_id": "radar_belegt",
            "felder": {"punkte": 1},
        },
        {"type": "homebrain/entfernen", "art": "hinweis", "eintrag_id": "radar_belegt"},
        {"type": "homebrain/zuruecknehmen", "nr": 1},
    ):
        res = await _ws(lese, **daten)
        assert not res["success"] and res["error"]["code"] == "unauthorized"
    res = await _ws(lese, type="homebrain/verlauf")
    assert res["success"]  # lesen darf jeder
