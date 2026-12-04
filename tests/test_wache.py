"""0.8: eigene KI-Dienste, Auffälligkeiten erkennen, einmal nachfragen. Alles simuliert, keine Hausdaten."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
import json

import pytest

from custom_components.homebrain.ki_dienst import (
    DienstFehler,
    baue_aufruf,
    lies_ergebnis,
    oeffentlich,
    speichere_dienst,
)
from custom_components.homebrain.wache import Wache, in_ruhezeit, pruefe_einstellungen

T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
GEHEIM = "geheim-123"


def minuten(m: float) -> datetime:
    return T0 + timedelta(minutes=m)


# --- eigene KI-Dienste ----------------------------------------------------------


def test_dienst_speichern_behaelt_token_und_zeigt_es_nie():
    dienste = speichere_dienst([], {"id": "mein", "art": "anthropic", "modell": "modell-x", "token": GEHEIM})
    dienste = speichere_dienst(dienste, {"id": "mein", "art": "anthropic", "modell": "modell-y", "token": ""})
    assert dienste[0]["token"] == GEHEIM and dienste[0]["modell"] == "modell-y"
    sicht = oeffentlich(dienste[0])
    assert GEHEIM not in json.dumps(sicht) and sicht["token_gesetzt"] is True


def test_dienst_pruefung():
    with pytest.raises(ValueError, match="Adresse"):
        speichere_dienst([], {"id": "lokal", "art": "openai", "modell": "m"})
    with pytest.raises(ValueError, match="Art"):
        speichere_dienst([], {"id": "x", "art": "sonstwas", "modell": "m"})
    with pytest.raises(ValueError, match="Kennung"):
        speichere_dienst([], {"id": "Mit Leerzeichen", "art": "anthropic", "modell": "m"})


def test_aufruf_anthropic_und_kompatibel():
    url, kopf, inhalt = baue_aufruf(
        {"id": "a", "art": "anthropic", "modell": "claude-opus-5-5", "token": GEHEIM}, "Hallo"
    )
    assert url.endswith("/v1/messages") and kopf["x-api-key"] == GEHEIM and "anthropic-version" in kopf
    assert inhalt["messages"] == [{"role": "user", "content": "Hallo"}] and inhalt["fallbacks"] == "default"
    assert GEHEIM not in json.dumps(inhalt)  # das Token steht nur in der Kopfzeile
    _, kopf, inhalt = baue_aufruf({"id": "a", "art": "anthropic", "modell": "anderes", "token": "t"}, "Hallo")
    assert "fallbacks" not in inhalt and "anthropic-beta" not in kopf
    url, kopf, inhalt = baue_aufruf(
        {"id": "o", "art": "openai", "url": "http://ki.test/v1", "modell": "m", "token": GEHEIM}, "Hallo"
    )
    assert url == "http://ki.test/v1/chat/completions" and kopf["authorization"] == f"Bearer {GEHEIM}"


def test_ergebnis_lesen_und_fehler():
    a = {"id": "a", "art": "anthropic"}
    gut = {
        "stop_reason": "end_turn",
        "content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "{}"}],
    }
    assert lies_ergebnis(a, 200, json.dumps(gut)) == "{}"
    with pytest.raises(DienstFehler, match="abgelehnt"):
        lies_ergebnis(a, 200, json.dumps({"stop_reason": "refusal", "content": []}))
    with pytest.raises(DienstFehler, match="Token"):
        lies_ergebnis(a, 401, json.dumps({"error": {"message": "invalid x-api-key"}}))
    with pytest.raises(DienstFehler):
        lies_ergebnis(a, 200, "kein json")
    o = {"id": "o", "art": "openai"}
    assert lies_ergebnis(o, 200, json.dumps({"choices": [{"message": {"content": "ja"}}]})) == "ja"


# --- Wache ----------------------------------------------------------------------


def frage(antwort="off", sicherheit=90, daten_ok=True, hinweise=()):
    return {
        "name": "Jemand im Raum",
        "antwort": antwort,
        "sicherheit": sicherheit,
        "wahrscheinlichkeit": 50,
        "daten_ok": daten_ok,
        "hinweise": [{"punkte": p} for p in hinweise],
    }


def test_unklar_wird_erst_nach_der_wartezeit_faellig_und_endet_wieder():
    w, e = Wache(), {"unklar_nach_min": 30}
    neu, _ = w.pruefe(minuten(0), e, {"f": frage(daten_ok=False)}, [], {})
    assert neu == [] and w.liste(minuten(0)) == []
    neu, _ = w.pruefe(minuten(31), e, {"f": frage(daten_ok=False)}, [], {})
    assert [x.id for x in neu] == ["unklar:f"]
    neu, _ = w.pruefe(minuten(40), e, {"f": frage(daten_ok=False)}, [], {})
    assert neu == [] and w.liste(minuten(40))[0]["dauer_min"] == 40  # nicht noch einmal melden
    _, beendet = w.pruefe(minuten(50), e, {"f": frage()}, [], {})
    assert [x.id for x in beendet] == ["unklar:f"] and w.liste(minuten(50)) == []


def test_schwach_widerspruch_und_ort_unbekannt():
    w = Wache()
    stand = {
        "schwach": frage(sicherheit=55),
        "streit": frage(hinweise=(3, 2, -4.5, -1)),
        "ort": {
            "name": "Wo",
            "antwort": "unbekannt",
            "sicherheit": 0,
            "kandidaten": [{"raum": "a", "name": "A"}],
        },
    }
    w.pruefe(minuten(0), {}, stand, [], {})
    neu, _ = w.pruefe(minuten(61), {}, stand, [], {})
    arten = {x.id: x for x in neu}
    assert set(arten) == {"schwach:schwach", "widerspruch:streit", "unklar:ort"}
    assert arten["widerspruch:streit"].massiv is True  # 5 dafür, 5,5 dagegen
    assert arten["unklar:ort"].auswahl == [{"wert": "a", "titel": "A"}]


def test_flattern_quelle_aus_und_selten_richtig_sind_massiv():
    w = Wache()
    for i in range(8):
        w.pruefe(minuten(i), {}, {"f": frage(antwort="on" if i % 2 else "off")}, [], {})
    assert "flattern:f" in w.episoden and w.episoden["flattern:f"].massiv
    w = Wache()
    aus = [{"quelle": "sensor.test", "verfuegbar": False}]
    w.pruefe(minuten(0), {}, {}, aus, {"f": {"anzahl": 10, "treffer": 4}})
    w.pruefe(minuten(31), {}, {"f": frage()}, aus, {"f": {"anzahl": 10, "treffer": 4}})
    # Alle Antworten haben Daten: Der Ausfall ist ersetzt, also nicht laut
    assert {x.id for x in w.episoden.values() if x.faellig and x.massiv} == {"trifft_selten:f"}
    assert "andere Sensoren springen ein" in w.episoden["quelle_aus:sensor.test"].text
    # Fehlen einer Antwort die Daten, wird der Ausfall laut gemeldet
    w = Wache()
    w.pruefe(minuten(0), {}, {"f": frage(daten_ok=False)}, aus, {})
    w.pruefe(minuten(31), {}, {"f": frage(daten_ok=False)}, aus, {})
    assert w.episoden["quelle_aus:sensor.test"].massiv


def test_nachfragen_nur_einmal_nur_wenn_eingeschaltet_und_nicht_in_der_ruhezeit():
    w = Wache()
    stand = {"f": frage(daten_ok=False)}
    w.pruefe(minuten(0), {}, stand, [], {})
    (ep,), _ = w.pruefe(minuten(31), {}, stand, [], {})
    tag = datetime(2026, 1, 5, 13, 0)
    nacht = datetime(2026, 1, 5, 23, 30)
    an = {"nachfragen_unklar": True, "notify": "notify.test"}
    assert w.darf_fragen(ep, {}, minuten(31), tag) is False  # nicht eingeschaltet
    assert w.darf_fragen(ep, an | {"notify": ""}, minuten(31), tag) is False  # kein Dienst gewählt
    assert w.darf_fragen(ep, an, minuten(31), nacht) is False  # Ruhezeit
    assert w.darf_fragen(ep, an | {"knoten": ["anderer"]}, minuten(31), tag) is False
    assert w.darf_fragen(ep, an, minuten(31), tag) is True
    w.gefragt(ep, minuten(31))
    assert w.darf_fragen(ep, an, minuten(40), tag) is False  # einmal reicht
    # neue Episode nach einer Pause: wieder eine Frage, aber höchstens so viele am Tag wie erlaubt
    w.pruefe(minuten(50), {}, {"f": frage()}, [], {})
    w.pruefe(minuten(60), {}, stand, [], {})
    (ep2,), _ = w.pruefe(minuten(91), {}, stand, [], {})
    assert w.darf_fragen(ep2, an, minuten(91), tag) is True
    assert w.darf_fragen(ep2, an | {"hoechstens_pro_tag": 1}, minuten(91), tag) is False


def test_einstellungen_pruefen_und_ruhezeit():
    assert pruefe_einstellungen({"unklar_nach_min": "45", "melden": 0}) == {
        "unklar_nach_min": 45,
        "melden": False,
    }
    for falsch in ({"gibt_es_nicht": 1}, {"unklar_nach_min": 0}, {"ruhe_von": "9 Uhr"}):
        with pytest.raises(ValueError):
            pruefe_einstellungen(falsch)
    e = {"ruhe_von": "22:00", "ruhe_bis": "07:00"}
    assert in_ruhezeit(e, datetime(2026, 1, 5, 6, 59)) and not in_ruhezeit(e, datetime(2026, 1, 5, 7, 0))
    assert not in_ruhezeit({"ruhe_von": "", "ruhe_bis": ""}, datetime(2026, 1, 5, 3, 0))


# --- in Home Assistant ----------------------------------------------------------


async def test_eigener_dienst_ueber_websocket(hass, setup, hass_ws_client, monkeypatch):
    from custom_components.homebrain import websocket_ki

    from .test_ki import _bereit

    await _bereit(hass, setup, monkeypatch)
    client = await hass_ws_client(hass)

    async def ruf(**msg):
        await client.send_json_auto_id(msg)
        return await client.receive_json()

    r = await ruf(type="homebrain/ki/dienste")
    assert r["result"] == {"ha": [], "ha_verfuegbar": False, "eigene": [], "standard": "ha", "woerter": []}
    r = await ruf(
        type="homebrain/ki/dienst_speichern", kennung="mein", art="anthropic", modell="m", token=GEHEIM
    )
    assert r["success"] and GEHEIM not in json.dumps(r) and r["result"]["eigene"][0]["token_gesetzt"]
    r = await ruf(type="homebrain/ki/dienst_waehlen", standard="eigen:mein")
    assert r["result"]["standard"] == "eigen:mein"

    gesendet = {}

    async def falsche_ki(_hass, dienst, text):
        gesendet.update(dienst=dienst, text=text)
        return json.dumps({"erklaerung": "passt so"})

    monkeypatch.setattr(websocket_ki, "frage_dienst", falsche_ki)
    r = await ruf(type="homebrain/ki/senden", ziel="Schläft Erika im Kinderzimmer?")
    assert r["success"], r
    assert r["result"]["dienst"] == "eigen:mein" and gesendet["dienst"]["token"] == GEHEIM
    assert "Erika" not in gesendet["text"] and GEHEIM not in gesendet["text"]
    # je Anfrage ein anderer Dienst: der von Home Assistant ist hier nicht eingerichtet
    r = await ruf(type="homebrain/ki/senden", ziel="Schläft jemand?", dienst="ha")
    assert r["error"]["code"] == "ki_fehler"
    r = await ruf(type="homebrain/ki/dienst_waehlen", loeschen="mein")
    assert r["result"] == {"ha": [], "ha_verfuegbar": False, "eigene": [], "standard": "ha", "woerter": []}


async def test_auffaellig_melden_und_einmal_nachfragen(hass, setup, hass_ws_client, monkeypatch):
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.homebrain import eintrag

    from .test_ki import _bereit

    await _bereit(hass, setup, monkeypatch)
    nachrichten = async_mock_service(hass, "notify", "handy")
    mitteilungen = async_mock_service(hass, "persistent_notification", "create")
    client = await hass_ws_client(hass)
    felder = {"nachfragen_unklar": True, "notify": "notify.handy", "unklar_nach_min": 1, "schwach_unter": 95}
    felder |= {"ruhe_von": "", "ruhe_bis": "", "knoten": ["waldi_lage"]}
    await client.send_json_auto_id({"type": "homebrain/einstellungen", "felder": felder})
    r = await client.receive_json()
    assert r["success"] and r["result"]["notify_dienste"] == ["notify.handy"]
    await client.send_json_auto_id({"type": "homebrain/einstellungen", "felder": {"unklar_nach_min": 0}})
    assert (await client.receive_json())["error"]["code"] == "ungueltig"

    rt = eintrag(hass).runtime_data
    start = dt_util.utcnow()
    monkeypatch.setattr(dt_util, "utcnow", lambda: start)
    rt.melder._takt()
    monkeypatch.setattr(dt_util, "utcnow", lambda: start + timedelta(minutes=2))
    rt.melder._takt()
    rt.melder._takt()  # zweiter Takt: keine zweite Frage
    await hass.async_block_till_done()
    assert len(nachrichten) == 1
    aktionen = nachrichten[0].data["data"]["actions"]
    assert aktionen and all(a["action"].startswith("HOMEBRAIN|waldi_lage|") for a in aktionen)
    assert mitteilungen == []  # nur unsicher, nicht massiv

    await client.send_json_auto_id({"type": "homebrain/auffaellig"})
    liste = (await client.receive_json())["result"]["liste"]
    assert {z["id"]: z["nachgefragt"] for z in liste} == {
        "schwach:waldi_ort": False,
        "unklar:waldi_lage": True,
    }

    vorher = len(rt.rueckmeldungen)
    hass.bus.async_fire("mobile_app_notification_action", {"action": aktionen[0]["action"]})
    hass.bus.async_fire("mobile_app_notification_action", {"action": "FREMD|x|y"})
    await hass.async_block_till_done()
    assert len(rt.rueckmeldungen) == vorher + 1 and rt.rueckmeldungen[-1]["quelle"] == "nachfrage"
