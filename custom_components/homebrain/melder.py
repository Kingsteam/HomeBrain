"""Auffälligkeiten melden und, wenn eingestellt, einmal nachfragen.

HomeBrain schaltet weiter nichts. Es kann aber eine Mitteilung in Home Assistant
anlegen und, nur wenn der Bewohner das einschaltet und einen Dienst wählt, eine
Nachfrage mit Antwort-Knöpfen schicken. Die Antwort zählt wie „Stimmt nicht“ im
Panel: als Rückmeldung und Prüfpunkt.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import AKTION_VORSILBE, DOMAIN, EREIGNIS_AUFFAELLIG, EREIGNIS_NACHFRAGE
from .wache import EINSTELLUNGEN, Episode, Wache

TAKT = timedelta(seconds=60)
ARTEN = {
    "unklar": "Antwort unklar",
    "schwach": "Antwort unsicher",
    "widerspruch": "Sensoren widersprechen sich",
    "flattern": "Antwort springt hin und her",
    "quelle_aus": "Sensor ausgefallen",
    "trifft_selten": "Antwort ist oft falsch",
}


class Melder:
    """Verbindet die Wache mit Home Assistant."""

    def __init__(self, hass: HomeAssistant, daten: Any, store: Store, einstellungen: dict[str, Any]) -> None:
        self.hass = hass
        self.daten = daten
        self.store = store
        self.einstellungen: dict[str, Any] = EINSTELLUNGEN | einstellungen
        self.wache = Wache()
        self._abmelden: list[CALLBACK_TYPE] = []

    @callback
    def async_start(self) -> None:
        self._abmelden.append(async_track_time_interval(self.hass, self._takt, TAKT))
        self._abmelden.append(self.hass.bus.async_listen("mobile_app_notification_action", self._bei_aktion))

    @callback
    def async_stop(self) -> None:
        for ab in self._abmelden:
            ab()
        self._abmelden.clear()

    def liste(self) -> list[dict[str, Any]]:
        return self.wache.liste(dt_util.utcnow())

    def notify_dienste(self) -> list[str]:
        return sorted(f"notify.{name}" for name in self.hass.services.async_services().get("notify", {}))

    async def async_setze(self, neu: dict[str, Any]) -> None:
        self.einstellungen = self.einstellungen | neu
        await self.store.async_save(self.einstellungen)

    def _treffer(self) -> dict[str, dict[str, int]]:
        je: dict[str, dict[str, int]] = {}
        for p in [*self.daten.rueckmeldungen, *self.daten.pruefpunkte]:
            knoten = p.get("knoten") or p.get("ortsfrage", "")
            z = je.setdefault(knoten, {"anzahl": 0, "treffer": 0})
            z["anzahl"] += 1
            z["treffer"] += int(p.get("vermutung") == p.get("richtig"))
        return je

    @callback
    def _takt(self, _now: datetime | None = None) -> None:
        jetzt = dt_util.utcnow()
        kern = self.daten.kern
        antworten = {k: kern.antwort(k) for k in kern.sichtbare()}
        neu, beendet = self.wache.pruefe(
            jetzt, self.einstellungen, antworten, kern.gesundheit(jetzt), self._treffer()
        )
        for ep in beendet:
            if ep.gemeldet:
                self.hass.async_create_task(self._mitteilung(ep, weg=True))
        for ep in neu:
            self.hass.bus.async_fire(EREIGNIS_AUFFAELLIG, ep.als_dict(jetzt))
            if ep.massiv and self.einstellungen["melden"]:
                ep.gemeldet = True
                self.hass.async_create_task(self._mitteilung(ep))
        for ep in self.wache.episoden.values():
            if ep.faellig and self.wache.darf_fragen(ep, self.einstellungen, jetzt, dt_util.as_local(jetzt)):
                self.wache.gefragt(ep, jetzt)
                self.hass.async_create_task(self._frage(ep))

    async def _mitteilung(self, ep: Episode, weg: bool = False) -> None:
        if not self.hass.services.has_service("persistent_notification", "create"):
            return
        kennung = f"{DOMAIN}_{ep.id}".replace(":", "_").replace(".", "_")
        if weg:
            await self.hass.services.async_call(
                "persistent_notification", "dismiss", {"notification_id": kennung}
            )
            return
        text = (
            f"{ARTEN.get(ep.art, ep.art)}: **{ep.name}**. {ep.text}.\n\n"
            "Im Panel HomeBrain steht mehr dazu. Unter „Neues Netz (KI)“ kann die KI das Netz ansehen und "
            "einen Verbesserungsvorschlag machen."
        )
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {"notification_id": kennung, "title": "HomeBrain: Auffälligkeit", "message": text},
        )

    async def _frage(self, ep: Episode) -> None:
        """Einmal nachfragen: Ereignis für eigene Automationen und Nachricht mit Antwort-Knöpfen."""
        frage = f"HomeBrain ist unsicher: {ep.name}? ({ep.text})"
        self.hass.bus.async_fire(
            EREIGNIS_NACHFRAGE, {"knoten": ep.knoten, "name": ep.name, "art": ep.art, "auswahl": ep.auswahl}
        )
        _, _, dienst = str(self.einstellungen["notify"]).partition(".")
        if not dienst or not self.hass.services.has_service("notify", dienst):
            return
        aktionen = [
            {"action": f"{AKTION_VORSILBE}|{ep.knoten}|{a['wert']}", "title": a["titel"]} for a in ep.auswahl
        ]
        daten = {
            "title": "HomeBrain fragt nach",
            "message": frage,
            "data": {"actions": aktionen, "tag": ep.id},
        }
        await self.hass.services.async_call("notify", dienst, daten)

    @callback
    def _bei_aktion(self, event: Event) -> None:
        """Antwort auf eine Nachfrage: zählt als Rückmeldung."""
        teile = str(event.data.get("action", "")).split("|")
        if len(teile) != 3 or teile[0] != AKTION_VORSILBE:
            return
        eintrag = self.daten.kern.melde(teile[1], teile[2])
        if eintrag is not None:
            self.daten.rueckmeldung_merken(eintrag | {"quelle": "nachfrage"})
