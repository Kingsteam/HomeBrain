"""WebSocket-Befehle für das Panel: Netz-Übersicht, Messpunkt-Bewertung, KI-Dialog."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import websocket as ws
from .anonym import (
    Schluessel,
    bereinige_text,
    katalog_anonym,
    merke_regelwerk,
    pruefpunkte_anonym,
    regelwerk_anonym,
)
from .bewertung import ablation, bewerte_kanten, kandidaten
from .const import DOMAIN
from .ki import baue_anfrage, baue_entwurf, lies_antwort
from .ki_dienst import DienstFehler, frage_dienst, oeffentlich, speichere_dienst
from .nachrechner import kennzahlen, spiele
from .schema import regelwerk_schema
from .wache import pruefe_einstellungen

KI_STAND = f"{DOMAIN}_ki"  # letzter Schlüsselsatz, nur im Speicher
KANDIDATEN_DOMAENEN = ("binary_sensor", "input_boolean", "device_tracker", "lock", "cover", "input_select")
MAX_KANDIDATEN_QUELLEN = 300
_TAGE = vol.All(vol.Coerce(float), vol.Range(min=0.01, max=30))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/netz"})
@callback
def ws_netz(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Alles, was das Panel für Antworten und Netz braucht, in einem Aufruf."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    kern = e.runtime_data.kern
    rw = kern.regelwerk
    quellen = {}
    for q in sorted(kern.quellen()):
        st = hass.states.get(q)
        quellen[q] = None if st is None else {"name": st.name, "zustand": st.state}
    connection.send_result(
        msg["id"],
        {
            "regelwerk": rw.to_dict(),
            "antworten": {k: kern.antwort(k) for k in kern.sichtbare()},
            "merkmale": {k: kern.antwort(k) for k in kern.merkmale},
            "quellen": quellen,
            "warnungen": rw.warnungen(),
            "offene_aenderungen": len(e.runtime_data.verlauf),
        },
    )


def _punkte(rt: Any) -> list[dict[str, Any]]:
    """Rückmeldungen und sichere Momente zusammen, nach Zeit."""
    alle = []
    for p in [*rt.rueckmeldungen, *rt.pruefpunkte]:
        knoten = p.get("knoten") or p.get("ortsfrage")
        if knoten and p.get("richtig") and p.get("zeit"):
            alle.append({**p, "knoten": knoten})
    return sorted(alle, key=lambda p: p["zeit"])


async def async_auswertung(
    hass: HomeAssistant, e: Any, tage: float, mit_ablation: bool, mit_kandidaten: bool
) -> dict[str, Any]:
    """Bewertung der Messpunkte. Mit Verlauf aus der Datenbank auch Kennzahlen, Weglass-Probe, Kandidaten."""
    rt = e.runtime_data
    rw = rt.kern.regelwerk
    punkte = _punkte(rt)
    aus: dict[str, Any] = {
        "tage": tage,
        "pruefpunkte": len(punkte),
        "bewertung": bewerte_kanten(rw, punkte),
        "gesundheit": rt.kern.gesundheit(dt_util.utcnow()),
    }
    ende = dt_util.utcnow()
    start = ende - timedelta(days=tage)
    quellen = sorted(rw.quellen())
    weitere: list[str] = []
    if mit_kandidaten:
        katalog = ws.katalog_von(hass, rw.quellen())
        weitere = [q.entity_id for q in katalog if q.domaene in KANDIDATEN_DOMAENEN and not q.im_regelwerk]
        weitere = [q for q in weitere if not q.startswith((f"binary_sensor.{DOMAIN}_", f"sensor.{DOMAIN}_"))]
        weitere = weitere[:MAX_KANDIDATEN_QUELLEN]
    if not quellen:
        return aus
    try:
        meldungen = await ws.async_lade_meldungen(hass, start, ende, [*quellen, *weitere])
    except Exception as err:
        aus["hinweis"] = f"Verlauf nicht lesbar: {err}"
        return aus
    wahrheit = []
    for p in rt.rueckmeldungen:
        try:
            zeit = datetime.fromisoformat(p["zeit"])
        except (KeyError, TypeError, ValueError):
            continue
        knoten = p.get("knoten") or p.get("ortsfrage")
        if knoten and p.get("richtig") and start < zeit <= ende:
            wahrheit.append({"zeit": zeit, "knoten": knoten, "wert": p["richtig"]})
    eigene = [m for m in meldungen if m.entity_id in set(quellen)]
    daten = rw.to_dict()

    def rechne() -> None:
        lauf = spiele(rw, eigene, start, ende, wahrheit=wahrheit, ortszeit=dt_util.as_local)
        aus["kennzahlen"] = kennzahlen(lauf)
        if mit_ablation:
            messbar = [k for k in aus["bewertung"] if k["art"] in ("hinweis", "beobachtung")]
            aus["ablation"] = ablation(
                daten, messbar, eigene, start, ende, wahrheit=wahrheit, ortszeit=dt_util.as_local
            )
        if mit_kandidaten:
            im_fenster = [p for p in punkte if start.isoformat() < p["zeit"]]
            aus["kandidaten"] = kandidaten(im_fenster, meldungen, set(quellen))

    await hass.async_add_executor_job(rechne)
    return aus


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/bewertung",
        vol.Optional("tage", default=7): _TAGE,
        vol.Optional("ablation", default=False): bool,
        vol.Optional("kandidaten", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_bewertung(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Welche Messpunkte tragen, welche schaden, welche fehlen? Ändert nichts."""
    if e := ws._eintrag(hass, connection, msg["id"]):
        connection.send_result(
            msg["id"], await async_auswertung(hass, e, msg["tage"], msg["ablation"], msg["kandidaten"])
        )


# --- KI-Dialog ------------------------------------------------------------------

_KI = {
    vol.Required("ziel"): vol.All(str, vol.Length(min=3, max=2000)),
    vol.Optional("dialog", default=list): [{vol.Required("rolle"): str, vol.Required("text"): str}],
    vol.Optional("mit_netz", default=True): bool,
    vol.Optional("mit_daten", default=False): bool,
    vol.Optional("tage", default=7): _TAGE,
}


def _namen(hass: HomeAssistant, s: Schluessel, katalog: list[Any], rw: Any) -> dict[str, str]:
    """Bekannte Namen (Personen, Räume, Geräte) → Schlüssel, um Freitext zu bereinigen."""
    from homeassistant.helpers import area_registry as ar

    namen: dict[str, str] = {}
    for q in katalog:
        namen[q.name] = namen[q.entity_id] = s.gib(q.entity_id, "q")
    for area in ar.async_get(hass).async_list_areas():
        namen[area.name] = s.gib(area.id, "r")
    for r in rw.raeume:
        namen[r.name] = namen[r.id] = s.gib(r.id, "r")
    for knoten in [*rw.fragen, *rw.ortsfragen, *rw.zustaende, *rw.merkmale]:
        namen[knoten.name] = namen[knoten.id] = s.text(knoten.id)
    for st in hass.states.async_all("person"):
        teile = [st.name, *st.name.split()]
        for teil in teile:
            namen[teil] = s.gib(f"person:{st.name}", "p")
    return namen


async def _anfrage(hass: HomeAssistant, e: Any, msg: dict) -> tuple[str, Schluessel]:
    rt = e.runtime_data
    rw = rt.kern.regelwerk
    s = Schluessel()
    merke_regelwerk(s, rw.to_dict())  # zuerst, damit Räume und Knoten ihre Schlüssel-Art bekommen
    katalog = ws.katalog_von(hass, rw.quellen())
    kat = katalog_anonym(s, katalog)
    netz = regelwerk_anonym(s, rw.to_dict()) if msg["mit_netz"] else None
    auszug = None
    if msg["mit_daten"]:
        roh = await async_auswertung(hass, e, msg["tage"], False, True)
        auszug = s.wandle({k: v for k, v in roh.items() if k != "pruefpunkte"})
        auszug["pruefpunkte"] = pruefpunkte_anonym(s, _punkte(rt), dt_util.as_local)
    namen = _namen(hass, s, katalog, rw)
    ziel = bereinige_text(s, msg["ziel"], namen)
    dialog = [{"rolle": d["rolle"], "text": bereinige_text(s, d["text"], namen)} for d in msg["dialog"]]
    text = baue_anfrage(ziel, dialog, kat, regelwerk_schema(), netz, auszug)
    hass.data[KI_STAND] = s
    return text, s


def _entwurf(hass: HomeAssistant, e: Any, text: str) -> dict[str, Any]:
    s: Schluessel | None = hass.data.get(KI_STAND)
    if s is None:
        raise ValueError("Es gibt keine offene Anfrage. Bitte zuerst eine Anfrage erzeugen.")
    antwort = lies_antwort(text)
    ergebnis = baue_entwurf(e.runtime_data.kern.regelwerk.to_dict(), antwort, s)
    for feld in ("rueckfrage", "erklaerung"):
        if ergebnis[feld]:
            ergebnis[feld] = s.zurueck({"name": ergebnis[feld]})["name"]
    ergebnis["messpunkte_fehlen"] = [s.zurueck({"name": t})["name"] for t in ergebnis["messpunkte_fehlen"]]
    return ergebnis


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ki/anfrage", **_KI})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_anfrage(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Zeigt genau den Text, der an die KI ginge. Sendet nichts."""
    if e := ws._eintrag(hass, connection, msg["id"]):
        text, s = await _anfrage(hass, e, msg)
        # Die Legende geht nur an die eigene Oberfläche, nie an die KI.
        legende = []
        for schluessel, klartext in sorted(s.her.items()):
            if schluessel.startswith("q"):
                state = hass.states.get(klartext)
                legende.append(
                    {"schluessel": schluessel, "klartext": klartext, "name": state.name if state else ""}
                )
        connection.send_result(
            msg["id"], {"anfrage": text, "zeichen": len(text), "schluessel": len(s.her), "legende": legende}
        )


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/ki/antwort", vol.Required("text"): vol.All(str, vol.Length(max=200000))}
)
@websocket_api.require_admin
@callback
def ws_ki_antwort(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Eine Antwort der KI (von Hand eingefügt) lesen und als Entwurf zurückgeben. Speichert nichts."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    try:
        connection.send_result(msg["id"], _entwurf(hass, e, msg["text"]))
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))


def _ha_dienste(hass: HomeAssistant) -> list[dict[str, str]]:
    return [{"entity_id": st.entity_id, "name": st.name} for st in hass.states.async_all("ai_task")]


async def _frage_ki(hass: HomeAssistant, rt: Any, wahl: str, text: str) -> str:
    """Den Text an den gewählten Dienst senden: „ha“, „ha:<entität>“ oder „eigen:<kennung>“."""
    art, _, ziel = wahl.partition(":")
    if art == "eigen":
        dienst = next((d for d in rt.ki["dienste"] if d["id"] == ziel), None)
        if dienst is None:
            raise DienstFehler("Diesen eigenen KI-Dienst gibt es nicht mehr.")
        return await frage_dienst(hass, dienst, text)
    if not hass.services.has_service("ai_task", "generate_data"):
        raise DienstFehler(
            "In Home Assistant ist kein KI-Dienst (AI Task) eingerichtet. Du kannst einen eigenen Dienst "
            "eintragen oder die Anfrage kopieren und die Antwort von Hand einfügen."
        )
    daten = {"task_name": "HomeBrain Netz", "instructions": text}
    if ziel:
        daten["entity_id"] = ziel
    try:
        antwort = await hass.services.async_call(
            "ai_task", "generate_data", daten, blocking=True, return_response=True
        )
    except Exception as err:
        raise DienstFehler(f"Der KI-Dienst von Home Assistant hat nicht geantwortet: {err}") from err
    roh = (antwort or {}).get("data")
    return json.dumps(roh) if isinstance(roh, dict) else str(roh or "")


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/ki/senden",
        **_KI,
        vol.Optional("ki_entitaet"): str,
        vol.Optional("dienst"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_senden(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Anfrage umschlüsseln, an den gewählten KI-Dienst senden, Entwurf zurückgeben. Speichert nichts."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    rt = e.runtime_data
    wahl = msg.get("dienst") or (f"ha:{msg['ki_entitaet']}" if msg.get("ki_entitaet") else rt.ki["standard"])
    text, _s = await _anfrage(hass, e, msg)
    try:
        ergebnis = _entwurf(hass, e, await _frage_ki(hass, rt, wahl, text))
    except DienstFehler as err:
        connection.send_error(msg["id"], "ki_fehler", str(err))
        return
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    connection.send_result(msg["id"], ergebnis | {"zeichen": len(text), "dienst": wahl})


# --- KI-Dienste -----------------------------------------------------------------


def _dienste(hass: HomeAssistant, rt: Any) -> dict[str, Any]:
    return {
        "ha": _ha_dienste(hass),
        "ha_verfuegbar": hass.services.has_service("ai_task", "generate_data"),
        "eigene": [oeffentlich(d) for d in rt.ki["dienste"]],
        "standard": rt.ki["standard"],
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ki/dienste"})
@websocket_api.require_admin
@callback
def ws_ki_dienste(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Welche KI-Dienste es gibt. Tokens werden nie zurückgegeben."""
    if e := ws._eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], _dienste(hass, e.runtime_data))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/ki/dienst_speichern",
        vol.Required("kennung"): str,
        vol.Optional("name"): str,
        vol.Required("art"): str,
        vol.Optional("url"): str,
        vol.Required("modell"): str,
        vol.Optional("token"): vol.All(str, vol.Length(max=500)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_dienst_speichern(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Eigenen KI-Dienst anlegen oder ändern. Ein leeres Token lässt das gespeicherte stehen."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    rt = e.runtime_data
    try:
        rt.ki["dienste"] = speichere_dienst(rt.ki["dienste"], msg | {"id": msg["kennung"]})
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    await rt.ki_store.async_save(rt.ki)
    connection.send_result(msg["id"], _dienste(hass, rt))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/ki/dienst_waehlen",
        vol.Optional("standard"): str,
        vol.Optional("loeschen"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_dienst_waehlen(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Den Standard-Dienst merken oder einen eigenen Dienst (samt Token) löschen."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    rt = e.runtime_data
    if weg := msg.get("loeschen"):
        rt.ki["dienste"] = [d for d in rt.ki["dienste"] if d["id"] != weg]
        if rt.ki["standard"] == f"eigen:{weg}":
            rt.ki["standard"] = "ha"
    if "standard" in msg:
        rt.ki["standard"] = msg["standard"]
    await rt.ki_store.async_save(rt.ki)
    connection.send_result(msg["id"], _dienste(hass, rt))


# --- Auffälligkeiten und Nachfragen ---------------------------------------------


def _auffaellig(rt: Any) -> dict[str, Any]:
    m = rt.melder
    return {"liste": m.liste(), "einstellungen": m.einstellungen, "notify_dienste": m.notify_dienste()}


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/auffaellig"})
@callback
def ws_auffaellig(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Was gerade auffällig ist (unklar, widersprüchlich, flatternd, Quelle aus) und die Einstellungen."""
    if e := ws._eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], _auffaellig(e.runtime_data))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/einstellungen", vol.Required("felder"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_einstellungen(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Melden und Nachfragen einstellen."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    try:
        neu = pruefe_einstellungen(msg["felder"])
    except (ValueError, TypeError) as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    await e.runtime_data.melder.async_setze(neu)
    connection.send_result(msg["id"], _auffaellig(e.runtime_data))


BEFEHLE = (
    ws_netz,
    ws_bewertung,
    ws_ki_anfrage,
    ws_ki_antwort,
    ws_ki_senden,
    ws_ki_dienste,
    ws_ki_dienst_speichern,
    ws_ki_dienst_waehlen,
    ws_auffaellig,
    ws_einstellungen,
)
