"""Der laufende Kern: hört auf die Quellen und rechnet das Netz neu."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
import time
from typing import Any

from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from .const import HALTEN_NACH_START_S, ORT_TAKT_S, SIGNAL_FRAGE
from .rechner import FragenStand, Netz, OrtStand, pruefe_bedingung, richtung
from .regelwerk import Regelwerk
from .sicherung import sichere

__all__ = ["FragenStand", "HomeBrainKern", "OrtStand", "pruefe_bedingung", "richtung"]


class HomeBrainKern(Netz):
    """Das Netz in Home Assistant: Quellen abonnieren, bei Änderungen und Fristen neu rechnen."""

    def __init__(self, hass: HomeAssistant, regelwerk: Regelwerk) -> None:
        super().__init__(regelwerk, hass.states.get, dt_util.as_local)
        self.bei_pruefpunkt: Callable[[dict[str, Any]], None] | None = None
        self.hass = hass
        self.rechenzeit_ms: float = 0.0
        self._rechenzeit_max_ms: float = 0.0
        self.rechnungen: int = 0
        self._abmelden: list[CALLBACK_TYPE] = []
        self._timer: dict[str, CALLBACK_TYPE] = {}
        self._gesendet: dict[str, Any] = {}

    @callback
    def async_start(self, gesichert: dict[str, Any] | None = None) -> None:
        """Erste Rechnung (mit dem Stand von vor dem Neustart) und Quellen abonnieren."""
        self._nach_rechnung(self.starte(dt_util.utcnow(), gesichert))
        if self.halten_bis is not None:
            self._abmelden.append(async_at_started(self.hass, self._ist_gestartet))
        if self.orte or self.zustaende:
            self._abmelden.append(
                async_track_time_interval(self.hass, self._takt, timedelta(seconds=ORT_TAKT_S))
            )
        if quellen := self.quellen():
            abo = async_track_state_change_event(self.hass, sorted(quellen), self._bei_aenderung)
            self._abmelden.append(abo)

    @callback
    def async_stop(self) -> None:
        for ab in self._abmelden:
            ab()
        self._abmelden.clear()
        for ab in self._timer.values():
            ab()
        self._timer.clear()

    @callback
    def _bei_aenderung(self, event: Event[EventStateChangedData]) -> None:
        if self.orte and event.data["entity_id"] in self.regelwerk.raumwechsel:
            self.raumwechsel(event.data.get("old_state"), event.data.get("new_state"), dt_util.utcnow())
        self.async_alles_neu_rechnen()

    @callback
    def _ist_gestartet(self, _hass: HomeAssistant) -> None:
        """Ab jetzt nur noch kurz auf Quellen warten, die noch fehlen."""
        if self.halten_bis is not None:
            frist = dt_util.utcnow() + timedelta(seconds=HALTEN_NACH_START_S)
            self.halten_bis = min(self.halten_bis, frist)
            self.async_alles_neu_rechnen()

    def stand_sichern(self) -> dict[str, Any]:
        """Der ganze Stand für die Datei, die den Neustart übersteht."""
        return sichere(self, dt_util.utcnow())

    @callback
    def _takt(self, _now: datetime) -> None:
        self.async_alles_neu_rechnen()

    @callback
    def async_orte_neu_rechnen(self) -> None:
        self.async_alles_neu_rechnen()

    @callback
    def async_neu_rechnen(self, _frage_id: str | None = None) -> None:
        self.async_alles_neu_rechnen()

    @callback
    def async_alles_neu_rechnen(self) -> None:
        start = time.perf_counter()
        naechste = self.rechne_alles(dt_util.utcnow())
        self.rechenzeit_ms = (time.perf_counter() - start) * 1000
        self._rechenzeit_max_ms = max(self._rechenzeit_max_ms, self.rechenzeit_ms)
        self.rechnungen += 1
        self._nach_rechnung(naechste)

    def _nach_rechnung(self, naechste: float | None) -> None:
        """Geänderte Antworten an die Entitäten melden und die nächste Frist planen."""
        if self.pruefpunkte:
            neue, self.pruefpunkte = self.pruefpunkte, []
            if self.bei_pruefpunkt is not None:
                for p in neue:
                    self.bei_pruefpunkt(p)
        for kennung in self.sichtbare():
            neu = self.antwort(kennung)
            if self._gesendet.get(kennung) != neu:
                self._gesendet[kennung] = neu
                async_dispatcher_send(self.hass, SIGNAL_FRAGE.format(kennung))
        self._plane("netz", naechste, self.async_alles_neu_rechnen)

    def ort_wiederherstellen(self, ortsfrage_id: str, raum: str, zeit: datetime) -> None:
        if self.ort_merken(ortsfrage_id, raum, zeit):
            self.async_alles_neu_rechnen()

    def melde_ort(self, ortsfrage_id: str, raum: str) -> dict[str, Any] | None:
        """Rückmeldung „ist gerade in diesem Raum“: festhalten und als starken Hinweis merken."""
        eintrag = self.ort_bestaetigen(ortsfrage_id, raum, dt_util.utcnow())
        if eintrag is not None:
            self.async_alles_neu_rechnen()
        return eintrag

    def melde(self, knoten: str, wert: str) -> dict[str, Any] | None:
        """Rückmeldung zu einem beliebigen Knoten: „richtig ist gerade dieser Wert“."""
        eintrag = self.bestaetige(knoten, wert, dt_util.utcnow())
        if eintrag is not None:
            self.async_alles_neu_rechnen()
        return eintrag

    def rechenzeit_abholen(self) -> float:
        """Längste Rechenzeit seit dem letzten Abholen (für den Diagnose-Sensor)."""
        wert, self._rechenzeit_max_ms = self._rechenzeit_max_ms, 0.0
        return wert

    @callback
    def _plane(self, schluessel: str, sekunden: float | None, rechnen: Callable[[], None]) -> None:
        """Nachrechnen, wenn eine Wartezeit abläuft (seit mindestens, Mindestdauer, Nachwirkung)."""
        alt = self._timer.pop(schluessel, None)
        if alt:
            alt()
        if sekunden is None:
            return

        @callback
        def _faellig(_now: datetime) -> None:
            self._timer.pop(schluessel, None)
            rechnen()

        self._timer[schluessel] = async_call_later(self.hass, timedelta(seconds=sekunden + 0.05), _faellig)
