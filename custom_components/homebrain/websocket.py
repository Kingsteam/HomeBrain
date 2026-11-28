"""WebSocket-Befehle: Regelwerk lesen, prüfen, speichern; Warum; Inventar."""

from __future__ import annotations

from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
import voluptuous as vol

from .const import DOMAIN
from .regelwerk import Regelwerk

_REGISTRIERT = f"{DOMAIN}_ws_registriert"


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
    connection.send_result(msg["id"], {"fehler": fehler, "unbekannte_quellen": unbekannt})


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
    rw, fehler = _lese(msg["regelwerk"])
    if rw is None or fehler:
        connection.send_error(msg["id"], "ungueltig", "; ".join(fehler))
        return
    alt = e.runtime_data.kern.regelwerk
    rw.version = alt.version + 1
    rw.grund = msg["grund"]
    user = connection.user
    rw.geaendert_von = user.name if user and user.name else ""
    await e.runtime_data.store.async_save(rw.to_dict())
    hass.config_entries.async_schedule_reload(e.entry_id)
    connection.send_result(msg["id"], {"version": rw.version})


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
