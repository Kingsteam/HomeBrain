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
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.util import dt as dt_util

from .const import (
    ATTR_NACH,
    ATTR_VON,
    ORT_TAKT_S,
    ORT_UNBEKANNT,
    ORT_WEG,
    SIGNAL_FRAGE,
    UNBEKANNT,
)
from .engine import Antwortzustand, Beitrag, Ergebnis, rechne
from .ort import Gedaechtnis, OrtBeitrag, OrtErgebnis, OrtZustand, RaumLage, rechne_ort
from .regelwerk import Bedingt, Bedingung, Frage, Ortsfrage, Regelwerk


def pruefe_bedingung(
    bedingung: Bedingung, state: State | None, jetzt: datetime
) -> tuple[bool | None, float | None]:
    """Trifft die Bedingung zu?

    Gibt (Ergebnis, Sekunden bis zur nächsten Prüfung) zurück. Ergebnis None
    heißt „weiß nicht“ (Quelle fehlt oder ist nicht verfügbar).
    """
    if state is None or str(state.state).lower() in UNBEKANNT:
        return None, None
    if bedingung.attribut:
        wert = state.attributes.get(bedingung.attribut)
        if wert is None or str(wert).lower() in UNBEKANNT:
            return None, None
        # Attribute haben keinen eigenen Zeitstempel: „seit“ zählt ab der letzten Aktualisierung.
        geaendert = state.last_updated
    else:
        wert = state.state
        geaendert = state.last_changed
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
    seit = (jetzt - geaendert).total_seconds()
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


@dataclass
class OrtStand:
    """Was ein Ort-Sensor über seine Ortsfrage wissen muss."""

    frage: Ortsfrage
    zustand: OrtZustand
    ergebnis: OrtErgebnis
    gedaechtnis: Gedaechtnis
    namen: dict[str, str]
    treffer: int = 0
    meldungen: int = 0

    @property
    def antwort(self) -> str:
        return self.zustand.antwort

    def attribute(self) -> dict[str, Any]:
        e = self.ergebnis
        a = self.antwort
        return {
            "raum_name": self.namen.get(a, {ORT_WEG: "weg", ORT_UNBEKANNT: "weiß nicht"}.get(a, a)),
            # in 5-%-Schritten, damit die Datenbank nicht bei jedem Nachlassen schreibt
            "sicherheit": int(round(e.sicherheit(a) * 20) * 5),
            "grund": e.grund(a, self.namen),
            "daten_ok": e.daten_ok,
            "seit": self.zustand.seit.isoformat(),
            "zuletzt_gesehen": self.gedaechtnis.raum,
            "rueckmeldungen": self.meldungen,
            "treffer": self.treffer,
            "kandidaten": e.kandidaten(self.namen),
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
        self._ort_quellen: set[str] = set()
        self.orte: dict[str, OrtStand] = {}
        self._raum_namen = {r.id: r.name for r in regelwerk.raeume}

    @property
    def aktive_ortsfragen(self) -> list[Ortsfrage]:
        return [o for o in self.regelwerk.ortsfragen if o.aktiv]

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
        for o in self.aktive_ortsfragen:
            self._ort_quellen |= {b.quelle for b in [*o.weg, *o.ausschluss_ausser]}
            for h in self.regelwerk.orthinweise_fuer(o.id):
                self._ort_quellen |= {h.quelle} | {b.quelle for b in h.auch}
            leer = OrtErgebnis(ORT_UNBEKANNT, {}, {}, False)
            zustand = OrtZustand(ORT_UNBEKANNT, jetzt)
            self.orte[o.id] = OrtStand(o, zustand, leer, Gedaechtnis(), self._raum_namen)
        if self.orte:
            self._ort_quellen |= {r.belegt for r in self.regelwerk.raeume}
            self._ort_quellen |= set(self.regelwerk.raumwechsel)
            self._rechne_orte(jetzt, start=True)
            self._abmelden.append(
                async_track_time_interval(self.hass, self._ort_takt, timedelta(seconds=ORT_TAKT_S))
            )
        quellen = set(self._fragen_je_quelle) | self._ort_quellen
        if quellen:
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
        for frage_id in self._fragen_je_quelle.get(event.data["entity_id"], ()):
            self.async_neu_rechnen(frage_id)
        if event.data["entity_id"] in self._ort_quellen:
            if event.data["entity_id"] in self.regelwerk.raumwechsel:
                self._raumwechsel(event.data.get("old_state"), event.data.get("new_state"))
            self.async_orte_neu_rechnen()

    def _raumwechsel(self, alt: State | None, neu: State | None) -> None:
        """Ein gemeldeter Weg von A nach B: wer zuletzt in A war, ist jetzt vermutlich in B."""
        if neu is None or str(neu.state).lower() in UNBEKANNT:
            return
        if alt is not None and alt.state == neu.state:
            return  # nur Attribute geändert, kein neues Ereignis
        von, nach = neu.attributes.get(ATTR_VON), neu.attributes.get(ATTR_NACH)
        if not von or nach not in self._raum_namen:
            return
        jetzt = dt_util.utcnow()
        for stand in self.orte.values():
            g = stand.gedaechtnis
            if stand.antwort == von or (g.raum == von and stand.antwort == ORT_UNBEKANNT):
                g.merke(nach, jetzt, stand.frage.gewichte.raumwechsel)

    @callback
    def _ort_takt(self, _now: datetime) -> None:
        self.async_orte_neu_rechnen()

    @callback
    def async_orte_neu_rechnen(self) -> None:
        start = time.perf_counter()
        self._rechne_orte(dt_util.utcnow())
        self.rechenzeit_ms = (time.perf_counter() - start) * 1000
        self._rechenzeit_max_ms = max(self._rechenzeit_max_ms, self.rechenzeit_ms)
        self.rechnungen += 1

    def _bedingt(self, b: Bedingt, jetzt: datetime) -> tuple[bool | None, float | None]:
        return pruefe_bedingung(b.bedingung, self.hass.states.get(b.quelle), jetzt)

    def _lage(self) -> list[RaumLage]:
        lage: list[RaumLage] = []
        for r in self.regelwerk.raeume:
            st = self.hass.states.get(r.belegt)
            belegt: bool | None = None
            personen: int | None = None
            if st is not None and str(st.state).lower() not in UNBEKANNT:
                belegt = st.state == r.belegt_wert
                try:
                    personen = int(st.attributes[r.personen_attribut]) if r.personen_attribut else None
                except (KeyError, TypeError, ValueError):
                    personen = None
            lage.append(RaumLage(r.id, r.name, belegt, personen, tuple(r.nachbarn)))
        return lage

    def _rechne_orte(self, jetzt: datetime, start: bool = False) -> None:
        """Alle Ortsfragen der Reihe nach (wegen des Ausschlusses)."""
        lage = self._lage()
        belegt = {r.raum: r.belegt for r in lage}
        naechste: float | None = None

        def frueher(w: float | None) -> None:
            nonlocal naechste
            if w is not None:
                naechste = w if naechste is None else min(naechste, w)

        for o in self.aktive_ortsfragen:
            stand = self.orte[o.id]
            weg_grund = None
            for b in o.weg_hart:
                trifft, warten = self._bedingt(b, jetzt)
                frueher(warten)
                if trifft:
                    weg_grund = b.name
                    break
            weg: list[OrtBeitrag] | None = None
            weg_bekannt = False
            if o.weg_gewogen:
                weg = []
                for b in o.weg_gewogen:
                    trifft, warten = self._bedingt(b, jetzt)
                    frueher(warten)
                    weg_bekannt = weg_bekannt or trifft is not None
                    if trifft:
                        weg.append(OrtBeitrag(b.name, b.punkte or 0.0))
            hinweise: dict[str, list[OrtBeitrag]] = {}
            for h in self.regelwerk.orthinweise_fuer(o.id):
                trifft, warten = pruefe_bedingung(h.bedingung, self.hass.states.get(h.quelle), jetzt)
                frueher(warten)
                for b in h.auch:
                    zusatz, warten = self._bedingt(b, jetzt)
                    frueher(warten)
                    trifft = trifft and zusatz
                if trifft:
                    hinweise.setdefault(h.raum, []).append(OrtBeitrag(h.name, h.punkte))
            besetzt: dict[str, float] = {}
            if o.ausschluss and not any(self._bedingt(b, jetzt)[0] for b in o.ausschluss_ausser):
                for andere in o.ausschluss:
                    a = self.orte.get(andere)
                    if a and a.antwort in belegt:
                        sicher = a.ergebnis.sicherheit(a.antwort)
                        if sicher >= o.gewichte.ausschluss_ab:
                            besetzt[a.antwort] = sicher
            e = rechne_ort(
                lage,
                hinweise,
                stand.gedaechtnis,
                jetzt,
                o.halbwertszeit_s,
                weg_grund,
                besetzt,
                gewichte=o.gewichte,
                weg=weg,
                weg_bekannt=weg_bekannt,
            )
            stand.ergebnis = e
            gewechselt = stand.zustand.aktualisiere(
                e, jetzt, 0.0 if start else o.mindestdauer_s, o.gewichte.wechsel_abstand
            )
            frueher(stand.zustand.faellig_in(jetzt, o.mindestdauer_s))
            a = stand.antwort
            g = stand.gedaechtnis
            if a == ORT_WEG:
                stand.gedaechtnis = Gedaechtnis()
            elif a in belegt and (gewechselt or g.raum is None or (g.raum == a and belegt[a])):
                # neu hier oder hier gesehen: frisch merken, eine Bestätigung nicht abschwächen.
                # Zeigt das Gedächtnis schon woanders hin (gemeldeter Raumwechsel), nicht zurücksetzen.
                rest = g.wert(jetzt, o.halbwertszeit_s) if g.raum == a else 0.0
                g.merke(a, jetzt, max(o.gewichte.gedaechtnis, rest))
            async_dispatcher_send(self.hass, SIGNAL_FRAGE.format(o.id))
        self._plane("ort", naechste, self.async_orte_neu_rechnen)

    def ort_wiederherstellen(self, ortsfrage_id: str, raum: str, zeit: datetime) -> None:
        """Nach einem Neustart: der zuletzt angezeigte Raum ist das Gedächtnis."""
        stand = self.orte.get(ortsfrage_id)
        if stand is None or raum not in self._raum_namen or stand.gedaechtnis.raum:
            return
        stand.gedaechtnis.merke(raum, zeit)
        self.async_orte_neu_rechnen()

    def melde_ort(self, ortsfrage_id: str, raum: str) -> dict[str, Any] | None:
        """Rückmeldung „ist gerade in diesem Raum“: festhalten und als starken Hinweis merken."""
        stand = self.orte.get(ortsfrage_id)
        if stand is None or (raum not in self._raum_namen and raum != ORT_WEG):
            return None
        jetzt = dt_util.utcnow()
        vermutung = stand.antwort
        eintrag = {
            "zeit": jetzt.isoformat(),
            "ortsfrage": ortsfrage_id,
            "vermutung": vermutung,
            "sicherheit": round(stand.ergebnis.sicherheit(vermutung) * 100),
            "richtig": raum,
            "kandidaten": stand.ergebnis.kandidaten(self._raum_namen),
        }
        stand.meldungen += 1
        stand.treffer += int(vermutung == raum)
        if raum == ORT_WEG:
            stand.gedaechtnis = Gedaechtnis()
        else:
            stand.gedaechtnis.bestaetigt(raum, jetzt, stand.frage.gewichte.meldung)
        self.async_orte_neu_rechnen()
        return eintrag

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
        self._plane(frage_id, naechste, lambda: self.async_neu_rechnen(frage_id))
        self.rechenzeit_ms = (time.perf_counter() - start) * 1000
        self._rechenzeit_max_ms = max(self._rechenzeit_max_ms, self.rechenzeit_ms)
        self.rechnungen += 1
        async_dispatcher_send(self.hass, SIGNAL_FRAGE.format(frage_id))

    def rechenzeit_abholen(self) -> float:
        """Längste Rechenzeit seit dem letzten Abholen (für den Diagnose-Sensor)."""
        wert, self._rechenzeit_max_ms = self._rechenzeit_max_ms, 0.0
        return wert

    @callback
    def _plane(self, schluessel: str, sekunden: float | None, rechnen: Callable[[], None]) -> None:
        """Nachrechnen, wenn eine Wartezeit abläuft (seit mindestens, Mindestdauer)."""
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

    def antwort(self, frage_id: str) -> dict[str, Any] | None:
        """Für den Dienst homebrain.frage und den Befehl „Warum?“."""
        if ort := self.orte.get(frage_id):
            return {"frage": frage_id, "name": ort.frage.name, "antwort": ort.antwort} | ort.attribute()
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
        ] + [
            {
                "frage": o.id,
                "name": o.name,
                "art": o.art,
                "aktiv": o.aktiv,
                "hinweise": len(self.regelwerk.orthinweise_fuer(o.id)),
                "quellen": sorted(
                    {h.quelle for h in self.regelwerk.orthinweise_fuer(o.id)}
                    | {b.quelle for b in [*o.weg, *o.ausschluss_ausser]}
                    | {r.belegt for r in self.regelwerk.raeume}
                ),
                "antwort": self.orte[o.id].antwort if o.id in self.orte else None,
                "daten_ok": self.orte[o.id].ergebnis.daten_ok if o.id in self.orte else None,
            }
            for o in self.regelwerk.ortsfragen
        ]


Abmelder = Callable[[], None]
