"""WebSocket-Befehle: Regelwerk lesen, prüfen, speichern; Warum; Inventar."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import aenderungen as ae
from .const import DOMAIN, MAX_VERLAUF
from .katalog import Quelle, anonymisiere, baue_katalog
from .nachrechner import Meldung, kennzahlen, lerne_gewohnheiten, spiele, vergleiche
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
        ws_gesundheit,
        ws_pruefpunkte,
        ws_melden,
        ws_nachrechnen,
    ):
        websocket_api.async_register_command(hass, handler)
    from .websocket_ki import BEFEHLE

    for handler in BEFEHLE:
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


def katalog_von(hass: HomeAssistant, im_regelwerk: set[str]) -> list[Quelle]:
    """Alle lesbaren Quellen von Home Assistant mit Bereich."""
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    ent_reg, dev_reg, area_reg = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)
    eintraege: list[dict[str, Any]] = []
    for st in hass.states.async_all():
        bereich = plattform = None
        nebensache = False
        if (eintrag := ent_reg.async_get(st.entity_id)) is not None:
            plattform = eintrag.platform
            nebensache = eintrag.entity_category is not None or eintrag.hidden_by is not None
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
                "zustand": st.state,
                "plattform": plattform,
                "nebensache": nebensache,
                "attributes": dict(st.attributes),
            }
        )
    return baue_katalog(eintraege, im_regelwerk)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/katalog", vol.Optional("anonym", default=False): bool}
)
@callback
def ws_katalog(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Sensorkatalog: alle Quellen, die ein Regelwerk nutzen kann.

    Mit `anonym`: Platzhalter statt Kennungen und Namen (für die KI); die
    Zuordnung bleibt nur im Speicher von Home Assistant.
    """
    if not (e := _eintrag(hass, connection, msg["id"])):
        return
    katalog = katalog_von(hass, e.runtime_data.kern.regelwerk.quellen())
    if not msg["anonym"]:
        connection.send_result(msg["id"], {"quellen": [q.to_dict() for q in katalog]})
        return
    quellen, zuordnung = anonymisiere(katalog)
    hass.data[ZUORDNUNG] = zuordnung
    connection.send_result(msg["id"], {"quellen": quellen})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/gesundheit"})
@callback
def ws_gesundheit(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Je Quelle: verfügbar, Alter der letzten Meldung, Anteil der Zeit im Widerspruch zur Antwort."""
    if e := _eintrag(hass, connection, msg["id"]):
        connection.send_result(msg["id"], e.runtime_data.kern.gesundheit(dt_util.utcnow()))


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/pruefpunkte"})
@callback
def ws_pruefpunkte(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Sichere Momente mit Vermutung, Wahrheit und Kanten-Werten, dazu die Trefferquote je Knoten."""
    if not (e := _eintrag(hass, connection, msg["id"])):
        return
    punkte = [*e.runtime_data.rueckmeldungen, *e.runtime_data.pruefpunkte]
    quote: dict[str, dict[str, int]] = {}
    for p in punkte:
        knoten = p.get("knoten") or p.get("ortsfrage", "")
        q = quote.setdefault(knoten, {"anzahl": 0, "treffer": 0})
        q["anzahl"] += 1
        q["treffer"] += int(p.get("vermutung") == p.get("richtig"))
    connection.send_result(msg["id"], {"pruefpunkte": e.runtime_data.pruefpunkte, "je_knoten": quote})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/melden", vol.Required("knoten"): str, vol.Required("wert"): str}
)
@websocket_api.require_admin
@callback
def ws_melden(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Rückmeldung zu einem beliebigen Knoten: „richtig ist gerade dieser Wert“."""
    if not (e := _eintrag(hass, connection, msg["id"])):
        return
    eintrag = e.runtime_data.kern.melde(msg["knoten"], msg["wert"])
    if eintrag is None:
        connection.send_error(msg["id"], "ungueltig", "Knoten oder Wert unbekannt")
        return
    e.runtime_data.rueckmeldung_merken(eintrag)
    connection.send_result(msg["id"], eintrag)


async def async_lade_meldungen(
    hass: HomeAssistant, start: datetime, ende: datetime, quellen: list[str]
) -> list[Meldung]:
    """Aufgezeichnete Zustände der Quellen aus der Datenbank von Home Assistant."""
    from homeassistant.components.recorder import get_instance, history

    def lade() -> dict[str, list[Any]]:
        return history.get_significant_states(
            hass,
            start,
            ende,
            entity_ids=quellen,
            include_start_time_state=True,
            significant_changes_only=False,
        )

    je_quelle = await get_instance(hass).async_add_executor_job(lade)
    return [
        Meldung(max(st.last_updated, start), entity_id, st.state, dict(st.attributes))
        for entity_id, zustaende in je_quelle.items()
        for st in zustaende
    ]


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/nachrechnen",
        vol.Optional("tage", default=7): vol.All(vol.Coerce(float), vol.Range(min=0.01, max=30)),
        vol.Optional("regelwerk"): dict,
        vol.Optional("gewohnheiten", default=False): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_nachrechnen(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Das geltende Regelwerk (und wahlweise einen Entwurf) über die Vergangenheit rechnen.

    Ändert nichts. Liefert Kennzahlen je Knoten; mit Entwurf auch den Vergleich.
    """
    if not (e := _eintrag(hass, connection, msg["id"])):
        return
    aktuell = e.runtime_data.kern.regelwerk
    entwurf: Regelwerk | None = None
    if "regelwerk" in msg:
        entwurf, fehler = _lese(msg["regelwerk"])
        if entwurf is None or fehler:
            connection.send_error(msg["id"], "ungueltig", "; ".join(fehler))
            return
    ende = dt_util.utcnow()
    start = ende - timedelta(days=msg["tage"])
    quellen = sorted(aktuell.quellen() | (entwurf.quellen() if entwurf else set()))
    if not quellen:
        connection.send_error(msg["id"], "leer", "Das Regelwerk nutzt keine Quellen")
        return
    try:
        meldungen = await async_lade_meldungen(hass, start, ende, quellen)
    except Exception as err:
        connection.send_error(msg["id"], "kein_verlauf", f"Verlauf nicht lesbar: {err}")
        return
    wahrheit = []
    for r in e.runtime_data.rueckmeldungen:
        try:
            zeit = datetime.fromisoformat(r["zeit"])
        except (KeyError, TypeError, ValueError):
            continue
        knoten = r.get("knoten") or r.get("ortsfrage")
        if knoten and r.get("richtig") and start < zeit <= ende:
            wahrheit.append({"zeit": zeit, "knoten": knoten, "wert": r["richtig"]})

    def rechne() -> dict[str, Any]:
        lauf = spiele(aktuell, meldungen, start, ende, wahrheit=wahrheit, ortszeit=dt_util.as_local)
        aus: dict[str, Any] = {
            "start": start.isoformat(),
            "ende": ende.isoformat(),
            "meldungen": len(meldungen),
            "rechnungen": lauf.rechnungen,
            "abgebrochen": lauf.abgebrochen,
            "kennzahlen": kennzahlen(lauf),
        }
        ziel = lauf
        if entwurf is not None:
            ziel = spiele(entwurf, meldungen, start, ende, wahrheit=wahrheit, ortszeit=dt_util.as_local)
            aus["vergleich"] = vergleiche(lauf, ziel)
            aus["abgebrochen"] = lauf.abgebrochen or ziel.abgebrochen
        if msg["gewohnheiten"]:
            aus["gewohnheiten"] = [
                g for k in ziel.verlauf for g in lerne_gewohnheiten(ziel, k, ortszeit=dt_util.as_local)
            ]
        return aus

    connection.send_result(msg["id"], await hass.async_add_executor_job(rechne))
