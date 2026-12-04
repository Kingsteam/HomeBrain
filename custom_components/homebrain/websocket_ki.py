"""WebSocket-Befehle für das Panel: Netz-Übersicht, Messpunkt-Bewertung, KI-Dialog."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
from typing import Any

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
import voluptuous as vol

from . import websocket as ws
from .anonym import (
    _SCHLUESSEL,
    Schluessel,
    bereinige_text,
    fehler_anonym,
    katalog_anonym,
    merke_regelwerk,
    pruefpunkte_anonym,
    regelwerk_anonym,
)
from .bewertung import ablation, bewerte_kanten, kandidaten, quellen_statistik
from .const import DOMAIN
from .ki import AntwortFehler, baue_anfrage, baue_entwurf, lies_antwort_genau
from .ki_dienst import DienstFehler, frage_dienst, oeffentlich, speichere_dienst
from .nachrechner import kennzahlen, spiele
from .regelwerk import Regelwerk
from .schema import regelwerk_schema
from .wache import pruefe_einstellungen
from .woerter import ist_harmlos, pruefe_woerter

KI_STAND = f"{DOMAIN}_ki"  # letzter Schlüsselsatz und Grundlage des Entwurfs, nur im Speicher
MAX_VORSCHLAEGE = 20
_LOGGER = logging.getLogger(__name__)
MAX_FEHLER_AN_KI = 12
# So oft bessert die KI einen Vorschlag mit Fehlern selbst nach, bevor der Bewohner ihn sieht.
SELBSTKORREKTUR_RUNDEN = 2
KORREKTUR_AUFTRAG = (
    "Dein Vorschlag ist angenommen, bis auf die Fehler unten. Behebe genau diese Fehler, jeden einzeln, "
    "und lass alles andere, wie es ist. Lässt sich ein Teil nicht retten, entferne ihn "
    "und sage es in der erklaerung."
)
NACHFASSEN = (
    "Antworte jetzt NUR mit dem JSON-Objekt, ohne Text davor oder danach, und viel kürzer: höchstens "
    "fünf Bausteine, keine Felder mit Vorgabewert. Den Rest schlägst du in der nächsten Runde vor."
)
RAT_BEI_UNLESBAR = (
    "Auch der zweite Versuch ging nicht. Das hilft: beim KI-Dienst eine längere Antwort erlauben "
    "(in Home Assistant beim AI Task „Maximum tokens“ höher stellen), ein stärkeres Modell wählen "
    "oder die Bitte in kleinere Schritte teilen."
)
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
        quellen[q] = (
            None
            if st is None
            else {
                "name": st.name,
                "zustand": st.state,
                "klasse": st.attributes.get("device_class"),
            }
        )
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
    vol.Optional("dialog", default=list): [
        {vol.Required("rolle"): str, vol.Required("text"): str, vol.Optional("vorschlaege"): [str]}
    ],
    vol.Optional("mit_netz", default=True): bool,
    vol.Optional("mit_daten", default=False): bool,
    vol.Optional("tage", default=7): _TAGE,
    # Messgrößen, die der Bewohner gleich mit dem Ziel vorschlägt (Entitäten aus dem Katalog)
    vol.Optional("vorschlaege", default=list): [str],
    # Entwurf aus der vorigen Runde: Darauf baut die nächste Antwort auf (gespeichert wird nichts)
    vol.Optional("basis"): dict,
    # Kennung eines eben angelegten Knotens: Die KI baut nur ihn aus und fügt ihn ins Netz ein
    vol.Optional("fokus"): vol.All(str, vol.Length(min=2, max=50)),
}


def _orte(hass: HomeAssistant, s: Schluessel, rw: Any) -> dict[str, str]:
    """Räume und Personen → Schlüssel. Damit bleiben sie in der Bezeichnung einer Quelle erkennbar."""
    from homeassistant.helpers import area_registry as ar

    namen: dict[str, str] = {}
    for area in ar.async_get(hass).async_list_areas():
        namen[area.name] = s.gib(area.id, "r")
    for r in rw.raeume:
        namen[r.name] = namen[r.id] = s.gib(r.id, "r")
    for st in hass.states.async_all("person"):
        for teil in [st.name, *st.name.split()]:
            namen[teil] = s.gib(f"person:{st.name}", "p")
    return namen


def _namen(
    s: Schluessel, katalog: list[Any], rw: Any, orte: dict[str, str], erlaubt: Any = ()
) -> tuple[dict[str, str], dict[str, str]]:
    """Bekannte Namen → Schlüssel, um Freitext zu bereinigen: (für den Bewohner, für Runden der KI).

    Im Text des Bewohners wird eine Kennung aus einem einzelnen gewöhnlichen Wort („nachts“,
    „tür“) nicht ersetzt, sonst wird aus „Nachts stimmt das nicht“ ein Rätsel. In den Runden der
    KI stehen Kennungen als Kennungen: Dort wird jede ersetzt, auch die der Kanten.
    """
    nutzer: dict[str, str] = {}
    ki: dict[str, str] = {}
    for q in katalog:
        nutzer[q.name] = nutzer[q.entity_id] = s.gib(q.entity_id, "q")
    nutzer.update(orte)
    for knoten in [*rw.fragen, *rw.ortsfragen, *rw.zustaende, *rw.merkmale]:
        nutzer[knoten.name] = ki[knoten.id] = s.text(knoten.id)
        if not ist_harmlos(knoten.id, erlaubt):
            nutzer[knoten.id] = ki[knoten.id]
    for kante in [*rw.hinweise, *rw.orthinweise, *rw.anker, *rw.gewohnheiten]:
        ki[kante.id] = s.text(kante.id)
        if "_" in kante.id:
            nutzer[kante.id] = ki[kante.id]
    return nutzer, nutzer | ki


async def _vorschlaege(
    hass: HomeAssistant, rt: Any, s: Schluessel, quellen: list[str], je_quelle: dict[str, Any], tage: float
) -> list[dict[str, Any]]:
    """Vorgeschlagene Messgrößen: Katalogzeile, was sie zuletzt taten, wie gut sie zur Wahrheit passen."""
    if not quellen:
        return []
    ende = dt_util.utcnow()
    start = ende - timedelta(days=tage)
    statistik: dict[str, Any] = {}
    trennt: list[dict[str, Any]] = []
    try:
        meldungen = await ws.async_lade_meldungen(hass, start, ende, quellen)
    except Exception:  # ohne Verlauf geht es auch: dann nur die Katalogzeile
        meldungen = []
    if meldungen:
        punkte = [p for p in _punkte(rt) if start.isoformat() < p["zeit"]]

        def rechne() -> None:
            statistik.update(quellen_statistik(meldungen, start, ende))
            trennt.extend(kandidaten(punkte, meldungen, set(), min_pruefpunkte=4, min_abstand=0.2))

        await hass.async_add_executor_job(rechne)
    aus = []
    for q in quellen:
        eintrag = dict(je_quelle[q])
        if q in statistik:
            eintrag["statistik"] = s.wandle(statistik[q])
        if passt := [k for k in trennt if k["quelle"] == q][:6]:
            eintrag["trennt"] = s.wandle(
                [{k: v for k, v in zeile.items() if k != "quelle"} for zeile in passt]
            )
        aus.append(eintrag)
    return aus


async def _anfrage(hass: HomeAssistant, e: Any, msg: dict) -> dict[str, Any]:
    """Den Text für die KI bauen. Gibt Text, Schlüsselsatz und Legende zurück; merkt sich den Stand."""
    rt = e.runtime_data
    rw = rt.kern.regelwerk
    basis = msg.get("basis")
    if basis is not None:
        try:
            rw = Regelwerk.from_dict(basis)
        except (KeyError, TypeError, ValueError) as err:
            raise ValueError(f"Der Entwurf aus der vorigen Runde ist nicht lesbar: {err}") from err
    daten = rw.to_dict()
    fokus = msg.get("fokus")
    if fokus and not (rw.frage(fokus) or rw.zustand(fokus) or rw.ortsfrage(fokus)):
        raise ValueError(f"Den neuen Knoten {fokus!r} gibt es im Entwurf nicht.")
    s = Schluessel()
    merke_regelwerk(s, daten)  # zuerst, damit Räume und Knoten ihre Schlüssel-Art bekommen
    katalog = ws.katalog_von(hass, rw.quellen())
    orte = _orte(hass, s, rw)
    weg: dict[str, list[str]] = {}
    kat = katalog_anonym(s, katalog, orte, rt.ki.get("woerter") or (), weg)
    je_quelle = {s.her[k["quelle"]]: k for k in kat}
    woerter = rt.ki.get("woerter") or ()
    netz = None
    if msg["mit_netz"] or basis is not None or fokus:
        netz = regelwerk_anonym(s, daten, orte, woerter, knapp=True)
    # Fehler im Entwurf der vorigen Runde: Die KI bekommt sie genau, zusammen mit dem Entwurf.
    # Bei der Selbstkorrektur kommen auch Fehler mit, die beim Einbauen auftraten (nicht nur die Prüfung).
    roh_fehler = msg.get("_fehler") or rw.validate()
    entwurf_fehler = fehler_anonym(s, roh_fehler[:MAX_FEHLER_AN_KI]) if basis is not None else None
    auszug = None
    if msg["mit_daten"]:
        roh = await async_auswertung(hass, e, msg["tage"], False, True)
        auszug = s.wandle({k: v for k, v in roh.items() if k != "pruefpunkte"})
        auszug["pruefpunkte"] = pruefpunkte_anonym(s, _punkte(rt), dt_util.as_local)
    namen, namen_ki = _namen(s, katalog, rw, orte, rt.ki.get("woerter") or ())

    alle: list[str] = []
    eigene = {f"schluss.{k.id}" for k in [*rw.fragen, *rw.ortsfragen, *rw.zustaende]}
    eigene |= {f"merkmal.{m.id}" for m in rw.merkmale}

    def mit_vorschlag(text: str, quellen: list[str], rolle: str = "nutzer") -> str:
        """Freitext bereinigen und dazuschreiben, welche Quellen der Bewohner dabei vorschlägt."""
        text = bereinige_text(s, text, namen if rolle == "nutzer" else namen_ki)
        gut = [q for q in quellen if q in je_quelle or q in eigene]  # Sensor oder Knoten aus dem Netz
        alle.extend(q for q in gut if q in je_quelle and q not in alle)
        return text + (f" [schlägt als Messpunkt vor: {', '.join(s.text(q) for q in gut)}]" if gut else "")

    ziel = mit_vorschlag(msg["ziel"], msg["vorschlaege"])
    dialog = [
        {"rolle": d["rolle"], "text": mit_vorschlag(d["text"], d.get("vorschlaege") or [], d["rolle"])}
        for d in msg["dialog"]
    ]
    vor = await _vorschlaege(hass, rt, s, alle[:MAX_VORSCHLAEGE], je_quelle, msg["tage"])
    text = baue_anfrage(
        ziel,
        dialog,
        kat,
        regelwerk_schema(),
        netz,
        auszug,
        vorschlaege=vor,
        ist_entwurf=basis is not None,
        entwurf_fehler=entwurf_fehler,
        fokus=s.hin.get(fokus) if fokus else None,
    )
    hass.data[KI_STAND] = (s, daten if basis is not None else None)
    # Die Legende geht nur an die eigene Oberfläche, nie an die KI.
    legende = [
        {
            "schluessel": k["quelle"],
            "klartext": q.entity_id,
            "name": q.name,
            "bezeichnung": k["bezeichnung"],
            "weggelassen": weg.get(q.entity_id, []),
        }
        for q in katalog
        if (k := je_quelle.get(q.entity_id))
    ]
    return {"text": text, "schluessel": s, "legende": legende}


def _entwurf(hass: HomeAssistant, e: Any, text: str) -> dict[str, Any]:
    stand = hass.data.get(KI_STAND)
    if stand is None:
        raise ValueError("Es gibt keine offene Anfrage. Bitte zuerst eine Anfrage erzeugen.")
    s, basis = stand
    try:
        antwort, abgeschnitten = lies_antwort_genau(text)
    except AntwortFehler:
        # Die Antwort enthält nur Schlüssel, keine Namen: Sie darf ins Protokoll.
        _LOGGER.warning("Antwort der KI nicht lesbar (%d Zeichen): %.300s … %s", len(text), text, text[-200:])
        raise
    grundlage = basis or e.runtime_data.kern.regelwerk.to_dict()
    # Namen der Entitäten nur für den Klartext im Haus; an die KI geht davon nichts
    namen = {st.entity_id: st.name for st in hass.states.async_all()}
    ergebnis = baue_entwurf(grundlage, antwort, s, abgeschnitten=abgeschnitten, namen=namen)
    if abgeschnitten or ergebnis["fehler"]:
        _LOGGER.warning(
            "Vorschlag der KI: %d Zeichen, abgeschnitten=%s, %d angenommen, %d Fehler: %s",
            len(text),
            abgeschnitten,
            len(ergebnis["aenderungen"]),
            len(ergebnis["fehler"]),
            "; ".join(ergebnis["fehler"][:5]),
        )
    lesbar = _lesbar(hass, s, ergebnis["entwurf"] or grundlage)
    for feld in ("rueckfrage", "erklaerung"):
        if ergebnis[feld]:
            ergebnis[feld] = lesbar(ergebnis[feld])
    ergebnis["messpunkte_fehlen"] = [lesbar(t) for t in ergebnis["messpunkte_fehlen"]]
    return ergebnis


def _lesbar(hass: HomeAssistant, s: Schluessel, regelwerk: dict[str, Any]) -> Any:
    """Text der KI für den Bewohner: statt der Schlüssel die Namen, die er kennt (bleibt im Haus)."""
    from homeassistant.helpers import area_registry as ar

    namen: dict[str, str] = {a.id: a.name for a in ar.async_get(hass).async_list_areas()}
    for liste in (
        "raeume",
        "fragen",
        "ortsfragen",
        "zustaende",
        "merkmale",
        "hinweise",
        "orthinweise",
        "anker",
    ):
        for e in regelwerk.get(liste) or []:
            if e.get("name"):
                namen[str(e["id"])] = str(e["name"])

    def name(schluessel: str) -> str:
        klar = s.her.get(schluessel)
        if klar is None:
            return schluessel
        if klar.startswith("person:"):
            return klar[7:]
        if schluessel.startswith("q") and (st := hass.states.get(klar)) is not None:
            return f"„{st.name}“"
        return f"„{namen[klar]}“" if klar in namen else klar

    return lambda text: _SCHLUESSEL.sub(lambda m: name(m.group(0)), text)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/ki/anfrage", **_KI})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_anfrage(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Zeigt genau den Text, der an die KI ginge. Sendet nichts."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    try:
        a = await _anfrage(hass, e, msg)
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    connection.send_result(
        msg["id"],
        {
            "anfrage": a["text"],
            "zeichen": len(a["text"]),
            "schluessel": len(a["schluessel"].her),
            "legende": a["legende"],
        },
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
    try:
        text = (await _anfrage(hass, e, msg))["text"]
        try:
            ergebnis = _entwurf(hass, e, await _frage_ki(hass, rt, wahl, text))
        except AntwortFehler as err:
            # Einmal von selbst nachfassen: Oft klappt es, wenn die KI weiß, was schiefging.
            nach = f"{text}\n\n## Deine letzte Antwort war nicht lesbar\n{err} {NACHFASSEN}"
            try:
                ergebnis = _entwurf(hass, e, await _frage_ki(hass, rt, wahl, nach))
            except AntwortFehler as err2:
                raise AntwortFehler(f"{err2} {RAT_BEI_UNLESBAR}") from err2
        ergebnis = await _selbst_korrigieren(hass, e, rt, wahl, msg, ergebnis)
    except DienstFehler as err:
        connection.send_error(msg["id"], "ki_fehler", str(err))
        return
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
    connection.send_result(msg["id"], ergebnis | {"zeichen": len(text), "dienst": wahl})


async def _selbst_korrigieren(
    hass: HomeAssistant, e: Any, rt: Any, wahl: str, msg: dict, ergebnis: dict[str, Any]
) -> dict[str, Any]:
    """Hat ein Vorschlag Fehler, bekommt die KI ihn mit genau diesen Fehlern zurück, bis zu
    SELBSTKORREKTUR_RUNDEN Mal. Der Bewohner sieht danach einen Entwurf, der möglichst ohne Fehler ist,
    mit allen Änderungen und der ersten Erklärung. Fragt die KI zurück, wird nicht nachgebessert."""
    runden = 0
    while ergebnis["fehler"] and not ergebnis["rueckfrage"] and runden < SELBSTKORREKTUR_RUNDEN:
        basis = ergebnis["entwurf"] or msg.get("basis")
        if basis is None:
            break
        nach = {
            **msg,
            "basis": basis,
            "_fehler": ergebnis["fehler"],
            "dialog": [
                *msg.get("dialog", []),
                {"rolle": "ki", "text": ergebnis["erklaerung"] or "Vorschlag"},
                {"rolle": "nutzer", "text": KORREKTUR_AUFTRAG},
            ],
        }
        text = (await _anfrage(hass, e, nach))["text"]
        try:
            neu = _entwurf(hass, e, await _frage_ki(hass, rt, wahl, text))
        except AntwortFehler:
            break
        runden += 1
        if not neu["aenderungen"] and len(neu["fehler"]) >= len(ergebnis["fehler"]):
            break  # nichts gewonnen: den besseren Stand behalten
        je = {(a["art"], a["id"]): a for a in [*ergebnis["aenderungen"], *neu["aenderungen"]]}
        neu["aenderungen"] = list(je.values())
        neu["entwurf"] = neu["entwurf"] or basis
        neu["erklaerung"] = ergebnis["erklaerung"] or neu["erklaerung"]
        neu["messpunkte_fehlen"] = ergebnis["messpunkte_fehlen"] or neu["messpunkte_fehlen"]
        if not neu["aenderungen"] or neu["entwurf"] is None:
            break
        ergebnis = neu
    return ergebnis | {"nachgebessert": runden}


# --- KI-Dienste -----------------------------------------------------------------


def _dienste(hass: HomeAssistant, rt: Any) -> dict[str, Any]:
    return {
        "ha": _ha_dienste(hass),
        "ha_verfuegbar": hass.services.has_service("ai_task", "generate_data"),
        "eigene": [oeffentlich(d) for d in rt.ki["dienste"]],
        "standard": rt.ki["standard"],
        "woerter": list(rt.ki.get("woerter") or []),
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


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/ki/woerter",
        vol.Required("woerter"): [vol.All(str, vol.Length(max=60))],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_ki_woerter(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    """Wörter, die in der Bezeichnung einer Quelle zusätzlich an die KI dürfen (z. B. Namen von Zonen)."""
    if not (e := ws._eintrag(hass, connection, msg["id"])):
        return
    rt = e.runtime_data
    try:
        rt.ki["woerter"] = pruefe_woerter(msg["woerter"])
    except ValueError as err:
        connection.send_error(msg["id"], "ungueltig", str(err))
        return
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
    ws_ki_woerter,
    ws_auffaellig,
    ws_einstellungen,
)
