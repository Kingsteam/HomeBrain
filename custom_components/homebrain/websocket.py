"""WebSocket-Befehle: Regelwerk lesen, prüfen, speichern; Warum; Inventar."""

from __future__ import annotations

import asyncio
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import aenderungen as ae
from .const import DOMAIN, MAX_VERLAUF
from .katalog import anonymisiere, baue_katalog
from .regelwerk import Regelwerk
from .schema import regelwerk_schema

_REGISTRIERT = f"{DOMAIN}_ws_registriert"
_SPERRE = f"{DOMAIN}_speichern"
_ART = vol.In(list(ae.ARTEN))
ZUORDNUNG = f"{DOMAIN}_katalog_zuordnung"  # Platzhalter → entity_id, nur im Speicher


def async_setup_websocket(hass: HomeAssistant) -> None:
    if hass.data.get(_REGISTRIERT):
        return
    hass.data[_REGISTRIERT] = True
    for handler in (
        ws_regelwerk_get,
        ws_regelwerk_pruefen,
        ws_regelwerk_setzen,
        ws_warum,
        ws_inventar,
        ws_rueckmeldungen,
        ws_aendern,
        ws_hinzufuegen,
        ws_entfernen,
        ws_verlauf,
        ws_zuruecknehmen,
        ws_schema,
        ws_katalog,
    ):
        websocket_api.async_register_command(hass, handler)


def _eintrag(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg_id: int):
    from . import eintrag

    e = eintrag(hass)
    if e is None:
        connection.send_error(msg_id, "nicht_geladen", "HomeBrain ist nicht geladen")
    return e


def _lese(daten: dict[str, Any]) -> tuple[Regelwerk | None, list[str]]:
    try:
        rw = Regelwerk.from_dict(daten)
    except (KeyError, TypeError, ValueError) as err:
        return None, [f"Regelwerk unlesbar: {err}"]
    return rw, rw.validate()


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/regelwerk/get"})
@callback
def ws_regelwerk_get(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if e := _eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], e.runtime_data.kern.regelwerk.to_dict())


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/regelwerk/pruefen", vol.Required("regelwerk"): dict}
)
@callback
def ws_regelwerk_pruefen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    rw, fehler = _lese(msg["regelwerk"])
    unbekannt = sorted(q for q in (rw.quellen() if rw else set()) if hass.states.get(q) is None)
    warnungen = rw.warnungen() if rw and not fehler else []
    connection.send_result(
        msg["id"], {"fehler": fehler, "warnungen": warnungen, "unbekannte_quellen": unbekannt}
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/regelwerk/setzen",
        vol.Required("regelwerk"): dict,
        vol.Optional("grund", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_regelwerk_setzen(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    e = _eintrag(hass, connection, msg["id"])
    if e is None:
        return
    alt = e.runtime_data.kern.regelwerk.to_dict()
    zeile = {"aktion": "setzen", "art": ae.GANZES, "id": "", "vorher": alt, "nachher": None}
    await _speichern(hass, connection, msg, e, msg["regelwerk"], msg["grund"], zeile)


async def _speichern(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict,
    e,
    daten: dict[str, Any],
    grund: str,
    zeile: dict[str, Any],
) -> None:
    """Prüfen, Version erhöhen, speichern, Verlauf schreiben, neu laden."""
    sperre = hass.data.setdefault(_SPERRE, asyncio.Lock())
    async with sperre:
        rw, fehler = _lese(daten)
        if rw is None or fehler:
            connection.send_error(msg["id"], "ungueltig", "; ".join(fehler))
            return
        rt = e.runtime_data
        rw.version = rt.kern.regelwerk.version + 1
        rw.grund = grund
        user = connection.user
        rw.geaendert_von = user.name if user and user.name else ""
        await rt.store.async_save(rw.to_dict())
        nr = (rt.verlauf[-1]["nr"] + 1) if rt.verlauf else 1
        rt.verlauf.append(
            {
                "nr": nr,
                "zeit": dt_util.utcnow().isoformat(),
                "wer": rw.geaendert_von,
                "grund": grund,
                "version": rw.version,
                **zeile,
            }
        )
        del rt.verlauf[:-MAX_VERLAUF]
        if rt.verlauf_store is not None:
            await rt.verlauf_store.async_save(rt.verlauf)
        hass.config_entries.async_schedule_reload(e.entry_id)
        connection.send_result(msg["id"], {"version": rw.version, "nr": nr})


def _aenderung(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict, tun
) -> tuple[Any, dict[str, Any], dict[str, Any]] | None:
    """Gemeinsamer Anfang für die Einzel-Änderungen. tun(daten) → (neu, zeile)."""
    e = _eintrag(hass, connection, msg["id"])
    if e is None:
        return None
    try:
        neu, zeile = tun(e.runtime_data.kern.regelwerk.to_dict())
    except ae.AenderungFehler as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return None
    return e, neu, zeile


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/aendern",
        vol.Required("art"): _ART,
        vol.Required("eintrag_id"): str,
        vol.Required("felder"): dict,
        vol.Optional("grund", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_aendern(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Einzelne Felder eines Eintrags ändern, z. B. Punkte oder aktiv."""

    def tun(daten):
        neu, vorher, nachher = ae.aendern(daten, msg["art"], msg["eintrag_id"], msg["felder"])
        return neu, {
            "aktion": "aendern",
            "art": msg["art"],
            "id": msg["eintrag_id"],
            "vorher": vorher,
            "nachher": nachher,
        }

    if r := _aenderung(hass, connection, msg, tun):
        await _speichern(hass, connection, msg, r[0], r[1], msg["grund"], r[2])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/hinzufuegen",
        vol.Required("art"): _ART,
        vol.Required("eintrag"): dict,
        vol.Optional("grund", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_hinzufuegen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    def tun(daten):
        neu, nachher = ae.hinzufuegen(daten, msg["art"], msg["eintrag"])
        return neu, {
            "aktion": "hinzufuegen",
            "art": msg["art"],
            "id": nachher["id"],
            "vorher": None,
            "nachher": nachher,
        }

    if r := _aenderung(hass, connection, msg, tun):
        await _speichern(hass, connection, msg, r[0], r[1], msg["grund"], r[2])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/entfernen",
        vol.Required("art"): _ART,
        vol.Required("eintrag_id"): str,
        vol.Optional("grund", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_entfernen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    def tun(daten):
        neu, vorher = ae.entfernen(daten, msg["art"], msg["eintrag_id"])
        return neu, {
            "aktion": "entfernen",
            "art": msg["art"],
            "id": msg["eintrag_id"],
            "vorher": vorher,
            "nachher": None,
        }

    if r := _aenderung(hass, connection, msg, tun):
        await _speichern(hass, connection, msg, r[0], r[1], msg["grund"], r[2])


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/verlauf", vol.Optional("ganz", default=False): bool}
)
@callback
def ws_verlauf(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Verlauf, neueste zuerst. Ohne „ganz“ ohne die gespeicherten ganzen Regelwerke."""
    if e := _eintrag(hass, connection, msg["id"]):
        zeilen = []
        for z in reversed(e.runtime_data.verlauf):
            if z.get("art") == ae.GANZES and not msg["ganz"]:
                z = {**z, "vorher": "(ganzes Regelwerk)" if z.get("vorher") else None}
            zeilen.append(z)
        connection.send_result(msg["id"], zeilen)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/zuruecknehmen",
        vol.Required("nr"): int,
        vol.Optional("grund", default=""): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_zuruecknehmen(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Eine Zeile des Verlaufs rückgängig machen (wird selbst wieder eine Zeile)."""
    e = _eintrag(hass, connection, msg["id"])
    if e is None:
        return
    zeile = next((z for z in e.runtime_data.verlauf if z.get("nr") == msg["nr"]), None)
    if zeile is None:
        connection.send_error(msg["id"], "unbekannt", f"Zeile {msg['nr']} gibt es im Verlauf nicht")
        return
    aktuell = e.runtime_data.kern.regelwerk.to_dict()
    try:
        neu, vorher, nachher = ae.zuruecknehmen(aktuell, zeile)
    except ae.AenderungFehler as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    if zeile["art"] == ae.GANZES:
        vorher = aktuell
    grund = msg["grund"] or f"Rücknahme von Nr. {msg['nr']}"
    neue_zeile = {
        "aktion": "zuruecknehmen",
        "art": zeile["art"],
        "id": zeile["id"],
        "vorher": vorher,
        "nachher": nachher,
        "zurueck_von": msg["nr"],
    }
    await _speichern(hass, connection, msg, e, neu, grund, neue_zeile)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/warum", vol.Required("frage"): str})
@callback
def ws_warum(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if e := _eintrag(hass, connection, msg["id"]):
        antwort = e.runtime_data.kern.antwort(msg["frage"])
        if antwort is None:
            connection.send_error(msg["id"], "unbekannt", "Diese Frage gibt es nicht")
        else:
            connection.send_result(msg["id"], antwort)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/inventar"})
@callback
def ws_inventar(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if e := _eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], e.runtime_data.kern.inventar())


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/rueckmeldungen"})
@callback
def ws_rueckmeldungen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    if e := _eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], e.runtime_data.rueckmeldungen)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/schema"})
@callback
def ws_schema(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Format des Regelwerks als JSON Schema (für KI-Vorschläge und Editoren)."""
    connection.send_result(msg["id"], regelwerk_schema())


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/katalog", vol.Optional("anonym", default=False): bool}
)
@callback
def ws_katalog(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Sensorkatalog: alle Quellen, die ein Regelwerk nutzen kann.

    Mit `anonym`: Platzhalter statt Kennungen und Namen (für die KI); die
    Zuordnung bleibt nur im Speicher von Home Assistant.
    """
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    if not (e := _eintrag(hass, connection, msg["id"])):
        return
    ent_reg, dev_reg, area_reg = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)
    eintraege: list[dict[str, Any]] = []
    for st in hass.states.async_all():
        bereich = None
        if (eintrag := ent_reg.async_get(st.entity_id)) is not None:
            area_id = eintrag.area_id
            if area_id is None and eintrag.device_id and (dev := dev_reg.async_get(eintrag.device_id)):
                area_id = dev.area_id
            if area_id and (area := area_reg.async_get_area(area_id)):
                bereich = area.id
        eintraege.append(
            {
                "entity_id": st.entity_id,
                "name": st.name,
                "bereich": bereich,
                "attributes": dict(st.attributes),
            }
        )
    katalog = baue_katalog(eintraege, e.runtime_data.kern.regelwerk.quellen())
    if not msg["anonym"]:
        connection.send_result(msg["id"], {"quellen": [q.to_dict() for q in katalog]})
        return
    quellen, zuordnung = anonymisiere(katalog)
    hass.data[ZUORDNUNG] = zuordnung
    connection.send_result(msg["id"], {"quellen": quellen})
