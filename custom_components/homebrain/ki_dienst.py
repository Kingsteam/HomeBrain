"""KI-Dienste für den KI-Dialog: der von Home Assistant oder ein selbst eingetragener.

Eigene Dienste liegen mit ihrem Token in einem eigenen Speicher von Home Assistant
(`.storage`), nie im Regelwerk und nie im Repo. Das Token verlässt das Haus nur als
Anmeldung beim jeweiligen Dienst und wird der Oberfläche nie zurückgegeben.

Bewusst ohne zusätzliche Python-Pakete (rohes HTTP über die Sitzung von Home
Assistant): Eine Abhängigkeit, die sich im Haus nicht installieren lässt, würde
verhindern, dass HomeBrain überhaupt lädt.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .const import KI_DIENST_ARTEN, MAX_KI_DIENSTE

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"
ANTHROPIC_MODELL = "claude-opus-5-5"
# Modelle, bei denen der Dienst eine abgelehnte Anfrage selbst an ein Ersatzmodell weitergeben kann
_MIT_ERSATZ = (
    "claude-opus-5-5",
    "claude-opus-5",
    "claude-fable-5-2",
    "claude-fable-5-1",
    "claude-sonnet-5-5",
)
MAX_AUSGABE = 16000
ZEITLIMIT_S = 300
_ID = re.compile(r"^[a-z0-9_]{1,40}$")


_GRUENDE = {
    401: "Das Token wurde abgelehnt.",
    403: "Kein Zugriff mit diesem Token.",
    404: "Adresse oder Modell gibt es nicht.",
    429: "Zu viele Anfragen oder Guthaben verbraucht.",
}


class DienstFehler(Exception):
    """Der Dienst hat nicht (brauchbar) geantwortet. Der Text ist für den Bewohner gedacht."""


def pruefe_dienst(d: dict[str, Any]) -> list[str]:
    fehler = []
    if not _ID.match(str(d.get("id", ""))):
        fehler.append("Kennung: nur a-z, 0-9 und _ (höchstens 40 Zeichen)")
    if d.get("art") not in KI_DIENST_ARTEN:
        fehler.append(f"Art muss eine von {', '.join(KI_DIENST_ARTEN)} sein")
    if not str(d.get("modell", "")).strip():
        fehler.append("Modell fehlt")
    if d.get("art") == "openai" and not re.match(r"^https?://[^\s]+$", str(d.get("url", ""))):
        fehler.append("Adresse fehlt (muss mit http:// oder https:// beginnen)")
    return fehler


def oeffentlich(d: dict[str, Any]) -> dict[str, Any]:
    """Was die Oberfläche sehen darf: alles außer dem Token."""
    return {k: v for k, v in d.items() if k != "token"} | {"token_gesetzt": bool(d.get("token"))}


def speichere_dienst(dienste: list[dict[str, Any]], neu: dict[str, Any]) -> list[dict[str, Any]]:
    """Dienst anlegen oder ändern. Ein leeres Token lässt das gespeicherte stehen."""
    alt = next((d for d in dienste if d["id"] == neu.get("id")), None)
    eintrag = {
        "id": str(neu.get("id", "")),
        "name": str(neu.get("name") or neu.get("id", "")),
        "art": neu.get("art"),
        "url": str(neu.get("url") or "").rstrip("/"),
        "modell": str(neu.get("modell") or "").strip(),
        "token": str(neu.get("token") or "") or (alt or {}).get("token", ""),
    }
    if fehler := pruefe_dienst(eintrag):
        raise ValueError("; ".join(fehler))
    rest = [d for d in dienste if d["id"] != eintrag["id"]]
    if len(rest) >= MAX_KI_DIENSTE:
        raise ValueError(f"Höchstens {MAX_KI_DIENSTE} eigene Dienste")
    return [*rest, eintrag]


def baue_aufruf(dienst: dict[str, Any], text: str) -> tuple[str, dict[str, str], dict[str, Any]]:
    """Adresse, Kopfzeilen und Inhalt des einen Aufrufs."""
    if dienst["art"] == "anthropic":
        kopf = {
            "content-type": "application/json",
            "x-api-key": dienst.get("token", ""),
            "anthropic-version": ANTHROPIC_VERSION,
        }
        inhalt: dict[str, Any] = {
            "model": dienst["modell"],
            "max_tokens": MAX_AUSGABE,
            "messages": [{"role": "user", "content": text}],
        }
        if dienst["modell"] in _MIT_ERSATZ:
            kopf["anthropic-beta"] = "server-side-fallback-2026-07-01"
            inhalt["fallbacks"] = "default"
        return ANTHROPIC_URL, kopf, inhalt
    kopf = {"content-type": "application/json"}
    if dienst.get("token"):
        kopf["authorization"] = f"Bearer {dienst['token']}"
    inhalt = {"model": dienst["modell"], "messages": [{"role": "user", "content": text}]}
    return f"{dienst['url']}/chat/completions", kopf, inhalt


def lies_ergebnis(dienst: dict[str, Any], status: int, roh: str) -> str:
    """Den Antworttext aus der Rückgabe des Dienstes holen."""
    try:
        daten = json.loads(roh)
    except ValueError:
        daten = None
    if status >= 400 or not isinstance(daten, dict):
        meldung = ""
        if isinstance(daten, dict) and isinstance(daten.get("error"), dict):
            meldung = str(daten["error"].get("message", ""))
        grund = _GRUENDE.get(status, "")
        raise DienstFehler(f"Der Dienst meldet einen Fehler ({status}). {grund} {meldung[:300]}".strip())
    if dienst["art"] == "anthropic":
        if daten.get("stop_reason") == "refusal":
            raise DienstFehler("Die KI hat die Anfrage abgelehnt.")
        text = "".join(b.get("text", "") for b in daten.get("content") or [] if b.get("type") == "text")
        if daten.get("stop_reason") == "max_tokens":
            raise DienstFehler(
                "Die Antwort der KI war zu lang und wurde abgeschnitten. Bitte das Ziel enger fassen."
            )
    else:
        wahl = (daten.get("choices") or [{}])[0]
        text = str((wahl.get("message") or {}).get("content") or "")
    if not text.strip():
        raise DienstFehler("Die KI hat keinen Text geliefert.")
    return text


async def frage_dienst(hass: Any, dienst: dict[str, Any], text: str) -> str:
    """Den Text an den eigenen Dienst senden und die Antwort als Text zurückgeben."""
    import aiohttp
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    url, kopf, inhalt = baue_aufruf(dienst, text)
    try:
        sitzung = async_get_clientsession(hass)
        async with sitzung.post(
            url, headers=kopf, json=inhalt, timeout=aiohttp.ClientTimeout(total=ZEITLIMIT_S)
        ) as antwort:
            return lies_ergebnis(dienst, antwort.status, await antwort.text())
    except TimeoutError as err:
        raise DienstFehler("Der Dienst hat nicht rechtzeitig geantwortet.") from err
    except aiohttp.ClientError as err:
        raise DienstFehler(f"Der Dienst ist nicht erreichbar: {type(err).__name__}") from err
