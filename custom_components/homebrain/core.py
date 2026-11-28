"""Der laufende Kern: hört auf die Quellen und rechnet die Fragen neu."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import time
from typing import Any

from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    State,
    callback,
)
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_call_later, async_track_state_change_event
from homeassistant.util import dt as dt_util

from .const import SIGNAL_FRAGE, UNBEKANNT
from .engine import Antwortzustand, Beitrag, Ergebnis, rechne
from .regelwerk import Bedingung, Frage, Regelwerk


def pruefe_bedingung(
    bedingung: Bedingung, state: State | None, jetzt: datetime
) -> tuple[bool | None, float | None]:
    """Trifft die Bedingung zu?

    Gibt (Ergebnis, Sekunden bis zur nächsten Prüfung) zurück. Ergebnis None
    heißt „weiß nicht“ (Quelle fehlt oder ist nicht verfügbar).
    """
    if state is None or str(state.state).lower() in UNBEKANNT:
        return None, None
    wert = state.state
    art = bedingung.art
    if art == "zustand_ist":
        trifft = str(wert) == str(bedingung.wert)
    elif art == "zustand_nicht":
        trifft = str(wert) != str(bedingung.wert)
    else:
        try:
            zahl = float(wert)
            grenze = float(bedingung.wert)
        except (TypeError, ValueError):
            return None, None
        trifft = zahl > grenze if art == "zahl_ueber" else zahl < grenze
    if not trifft or bedingung.seit_mindestens_s <= 0:
        return trifft, None
    seit = (jetzt - state.last_changed).total_seconds()
    if seit >= bedingung.seit_mindestens_s:
        return True, None
    return False, bedingung.seit_mindestens_s - seit


@dataclass
class FragenStand:
    """Was ein Sensor über seine Frage wissen muss."""

    frage: Frage
    zustand: Antwortzustand
    ergebnis: Ergebnis

    @property
    def antwort(self) -> bool:
        return self.zustand.antwort

    def attribute(self) -> dict[str, Any]:
        e = self.ergebnis
        return {
            "sicherheit": round(Antwortzustand.sicherheit(self.antwort, e) * 100),
            "wahrscheinlichkeit": round(e.wahrscheinlichkeit * 100),
            "grund": e.grund(self.frage, self.antwort),
            "daten_ok": e.daten_ok,
            "seit": self.zustand.seit.isoformat(),
            "hinweise": [
                {
                    "name": b.hinweis.name,
                    "quelle": b.hinweis.quelle,
                    "trifft_zu": b.trifft_zu,
                    "punkte": b.punkte,
                }
                for b in e.beitraege
            ],
        }


class HomeBrainKern:
    """Hält das Regelwerk, verfolgt die Quellen und rechnet bei Änderungen neu."""

    def __init__(self, hass: HomeAssistant, regelwerk: Regelwerk) -> None:
        self.hass = hass
        self.regelwerk = regelwerk
        self.stand: dict[str, FragenStand] = {}
        self.rechenzeit_ms: float = 0.0
        self._rechenzeit_max_ms: float = 0.0
        self.rechnungen: int = 0
        self._abmelden: list[CALLBACK_TYPE] = []
        self._timer: dict[str, CALLBACK_TYPE] = {}
        self._fragen_je_quelle: dict[str, set[str]] = {}

    @property
    def aktive_fragen(self) -> list[Frage]:
        return [f for f in self.regelwerk.fragen if f.aktiv]

    @callback
    def async_start(self) -> None:
        """Erste Rechnung und Quellen abonnieren."""
        jetzt = dt_util.utcnow()
        for frage in self.aktive_fragen:
            for h in self.regelwerk.hinweise_fuer(frage.id):
                self._fragen_je_quelle.setdefault(h.quelle, set()).add(frage.id)
            ergebnis, _ = self._rechne(frage, jetzt)
            zustand = Antwortzustand(antwort=False, seit=jetzt)
            # Start ohne Mindestdauer: sofort die Antwort aus den jetzigen Daten.
            zustand.antwort = zustand.ziel(frage, ergebnis)
            zustand.letzte = ergebnis
            self.stand[frage.id] = FragenStand(frage, zustand, ergebnis)
        if self._fragen_je_quelle:
            self._abmelden.append(
                async_track_state_change_event(self.hass, list(self._fragen_je_quelle), self._bei_aenderung)
            )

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
        for frage_id in self._fragen_je_quelle.get(event.data["entity_id"], ()):
            self.async_neu_rechnen(frage_id)

    def _rechne(self, frage: Frage, jetzt: datetime) -> tuple[Ergebnis, float | None]:
        """Rechnet eine Frage. Gibt auch zurück, wann ein „seit mindestens“ fällig wird."""
        beitraege: list[Beitrag] = []
        naechste: float | None = None
        for h in self.regelwerk.hinweise_fuer(frage.id):
            trifft, warten = pruefe_bedingung(h.bedingung, self.hass.states.get(h.quelle), jetzt)
            beitraege.append(Beitrag(h, trifft, h.punkte if trifft else 0.0))
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
        return rechne(frage, beitraege), naechste

    @callback
    def async_neu_rechnen(self, frage_id: str) -> None:
        stand = self.stand.get(frage_id)
        if stand is None:
            return
        start = time.perf_counter()
        jetzt = dt_util.utcnow()
        ergebnis, naechste = self._rechne(stand.frage, jetzt)
        stand.ergebnis = ergebnis
        stand.zustand.aktualisiere(stand.frage, ergebnis, jetzt)
        faellig = stand.zustand.faellig_in(stand.frage, jetzt)
        if faellig is not None:
            naechste = faellig if naechste is None else min(naechste, faellig)
        self._plane(frage_id, naechste)
        self.rechenzeit_ms = (time.perf_counter() - start) * 1000
        self._rechenzeit_max_ms = max(self._rechenzeit_max_ms, self.rechenzeit_ms)
        self.rechnungen += 1
        async_dispatcher_send(self.hass, SIGNAL_FRAGE.format(frage_id))

    def rechenzeit_abholen(self) -> float:
        """Längste Rechenzeit seit dem letzten Abholen (für den Diagnose-Sensor)."""
        wert, self._rechenzeit_max_ms = self._rechenzeit_max_ms, 0.0
        return wert

    @callback
    def _plane(self, frage_id: str, sekunden: float | None) -> None:
        """Nachrechnen, wenn eine Wartezeit abläuft (seit mindestens, Mindestdauer)."""
        alt = self._timer.pop(frage_id, None)
        if alt:
            alt()
        if sekunden is None:
            return

        @callback
        def _faellig(_now: datetime) -> None:
            self._timer.pop(frage_id, None)
            self.async_neu_rechnen(frage_id)

        self._timer[frage_id] = async_call_later(self.hass, timedelta(seconds=sekunden + 0.05), _faellig)

    def antwort(self, frage_id: str) -> dict[str, Any] | None:
        """Für den Dienst homebrain.frage und den Befehl „Warum?“."""
        stand = self.stand.get(frage_id)
        if stand is None:
            return None
        return {"frage": frage_id, "name": stand.frage.name, "antwort": stand.antwort} | (stand.attribute())

    def inventar(self) -> list[dict[str, Any]]:
        return [
            {
                "frage": f.id,
                "name": f.name,
                "bereich": f.bereich,
                "aktiv": f.aktiv,
                "hinweise": len(self.regelwerk.hinweise_fuer(f.id)),
                "quellen": sorted({h.quelle for h in self.regelwerk.hinweise_fuer(f.id)}),
                "antwort": self.stand[f.id].antwort if f.id in self.stand else None,
                "daten_ok": self.stand[f.id].ergebnis.daten_ok if f.id in self.stand else None,
            }
            for f in self.regelwerk.fragen
        ]


Abmelder = Callable[[], None]
