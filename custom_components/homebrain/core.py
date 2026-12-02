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
from .engine import (
    Antwortzustand,
    Beitrag,
    Ergebnis,
    kantenbeitrag,
    rechne,
    staerkste_je_gruppe,
    wahrscheinlichkeit,
)
from .netz import MerkmalStand
from .ort import Gedaechtnis, OrtBeitrag, OrtErgebnis, OrtZustand, RaumLage, rechne_ort
from .regelwerk import Bedingt, Bedingung, Frage, Ortsfrage, Regelwerk, verweis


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


def richtung(p: float | None, bedingung: Bedingung) -> float | None:
    """Wahrscheinlichkeit eines Ja/Nein-Knotens (Merkmal, Frage) durch die Bedingung lesen.

    zustand_ist on (oder ohne Wert) → p; off oder zustand_nicht on → 1 - p;
    zahl_ueber/zahl_unter vergleichen die Wahrscheinlichkeit in Prozent (→ 0 oder 1).
    """
    if p is None:
        return None
    if bedingung.art in ("zahl_ueber", "zahl_unter"):
        try:
            grenze = float(bedingung.wert)
        except (TypeError, ValueError):
            return None
        prozent = p * 100
        return float(prozent > grenze if bedingung.art == "zahl_ueber" else prozent < grenze)
    ja = str(bedingung.wert).lower() != "off"
    if bedingung.art == "zustand_nicht":
        ja = not ja
    return p if ja else 1.0 - p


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
        self._quellen: set[str] = set()
        self.orte: dict[str, OrtStand] = {}
        self.merkmale: dict[str, MerkmalStand] = {}
        self._raum_namen = {r.id: r.name for r in regelwerk.raeume}
        ordnung, _fehler = regelwerk.reihenfolge()
        aktiv = {("frage", f.id) for f in self.aktive_fragen}
        aktiv |= {("ortsfrage", o.id) for o in self.aktive_ortsfragen}
        aktiv |= {("merkmal", m.id) for m in regelwerk.merkmale if m.aktiv}
        # Rechenreihenfolge: jeder Knoten nach seinen Quellen (Kreise lehnt validate() ab)
        self._ordnung = [n for n in ordnung if n in aktiv]
        self._gesendet: dict[str, Any] = {}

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
        leer_frage = Ergebnis(0.0, 0.5, False, [])
        for frage in self.aktive_fragen:
            zustand = Antwortzustand(antwort=False, seit=jetzt)
            self.stand[frage.id] = FragenStand(frage, zustand, leer_frage)
        for o in self.aktive_ortsfragen:
            leer = OrtErgebnis(ORT_UNBEKANNT, {}, {}, False)
            zustand = OrtZustand(ORT_UNBEKANNT, jetzt)
            self.orte[o.id] = OrtStand(o, zustand, leer, Gedaechtnis(), self._raum_namen)
        for m in self.regelwerk.merkmale:
            if m.aktiv:
                self.merkmale[m.id] = MerkmalStand(m)
        self._quellen = set(self.regelwerk.quellen())
        if self.orte:
            self._quellen |= set(self.regelwerk.raumwechsel)
        self._rechne_alles(jetzt, start=True)
        if self.orte:
            self._abmelden.append(
                async_track_time_interval(self.hass, self._ort_takt, timedelta(seconds=ORT_TAKT_S))
            )
        if self._quellen:
            abo = async_track_state_change_event(self.hass, sorted(self._quellen), self._bei_aenderung)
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
            self._raumwechsel(event.data.get("old_state"), event.data.get("new_state"))
        self.async_alles_neu_rechnen()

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
        self.async_alles_neu_rechnen()

    @callback
    def async_neu_rechnen(self, _frage_id: str | None = None) -> None:
        self.async_alles_neu_rechnen()

    @callback
    def async_alles_neu_rechnen(self) -> None:
        start = time.perf_counter()
        self._rechne_alles(dt_util.utcnow())
        self.rechenzeit_ms = (time.perf_counter() - start) * 1000
        self._rechenzeit_max_ms = max(self._rechenzeit_max_ms, self.rechenzeit_ms)
        self.rechnungen += 1

    def wert(self, quelle: str, bedingung: Bedingung, jetzt: datetime) -> tuple[float | None, float | None]:
        """Wie sicher eine Quelle zutrifft (0-1, None = weiß nicht) und wann neu zu prüfen ist.

        Entitäten und Merkmale liefern 0 oder 1, Schlüsse (Fragen, Ortsfragen)
        ihre Wahrscheinlichkeit. Verweise zeigen immer auf Knoten, die in dieser
        Runde schon gerechnet sind (Reihenfolge aus Regelwerk.reihenfolge()).
        """
        art, ziel = verweis(quelle)
        if art == "entitaet":
            trifft, warten = pruefe_bedingung(bedingung, self.hass.states.get(quelle), jetzt)
            return (None if trifft is None else float(trifft)), warten
        if art == "merkmal":
            m = self.merkmale.get(ziel)
            p = None if m is None or m.wert is None else float(m.wert)
            return richtung(p, bedingung), None
        if (stand := self.stand.get(ziel)) is not None:
            e = stand.ergebnis
            if not e.daten_ok:
                return None, None
            if bedingung.art in ("zahl_ueber", "zahl_unter"):
                # Schwelle in Prozent: die angezeigte Wahrscheinlichkeit
                return richtung(e.wahrscheinlichkeit, bedingung), None
            # Weitergegeben wird nur, was die Hinweise beitragen, nicht die Grundannahme
            # (startwert): die hat der nächste Knoten selbst, sonst zählte sie doppelt.
            return richtung(wahrscheinlichkeit(e.punkte - stand.frage.startwert), bedingung), None
        if (ort := self.orte.get(ziel)) is not None:
            p = ort.ergebnis.anteil(str(bedingung.wert))
            if p is not None and bedingung.art == "zustand_nicht":
                p = 1.0 - p
            return p, None
        return None, None

    def _bedingt(self, b: Bedingt, jetzt: datetime) -> tuple[bool | None, float | None]:
        p, warten = self.wert(b.quelle, b.bedingung, jetzt)
        return (None if p is None else p >= 0.5), warten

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

    def _rechne_alles(self, jetzt: datetime, start: bool = False) -> None:
        """Das ganze Netz der Reihe nach: Merkmale, Fragen, Ortsfragen nach ihren Quellen."""
        lage = self._lage() if self.orte else []
        naechste: float | None = None
        for art, kennung in self._ordnung:
            if art == "merkmal":
                w = self._rechne_merkmal(self.merkmale[kennung], jetzt)
            elif art == "frage":
                w = self._rechne_frage(self.stand[kennung], jetzt, start)
            else:
                w = self._rechne_ortsfrage(self.orte[kennung], lage, jetzt, start)
            if w is not None:
                naechste = w if naechste is None else min(naechste, w)
        for kennung in [*self.stand, *self.orte]:
            jetzt_attr = self.antwort(kennung)
            if self._gesendet.get(kennung) != jetzt_attr:
                self._gesendet[kennung] = jetzt_attr
                async_dispatcher_send(self.hass, SIGNAL_FRAGE.format(kennung))
        self._plane("netz", naechste, self.async_alles_neu_rechnen)

    def _rechne_merkmal(self, stand: MerkmalStand, jetzt: datetime) -> float | None:
        m = stand.merkmal
        teile = m.teile if m.art == "mindestens" else [Bedingt(m.name, m.quelle, m.bedingung)]
        werte: list[bool | None] = []
        naechste: float | None = None
        for b in teile:
            trifft, warten = self._bedingt(b, jetzt)
            werte.append(trifft)
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
        w = stand.rechne(werte, jetzt)
        if w is not None:
            naechste = w if naechste is None else min(naechste, w)
        return naechste

    def _rechne_frage(self, stand: FragenStand, jetzt: datetime, start: bool) -> float | None:
        ergebnis, naechste = self._rechne(stand.frage, jetzt)
        stand.ergebnis = ergebnis
        if start:
            # Start ohne Mindestdauer: sofort die Antwort aus den jetzigen Daten.
            stand.zustand.antwort = stand.zustand.ziel(stand.frage, ergebnis)
            stand.zustand.letzte = ergebnis
            return naechste
        stand.zustand.aktualisiere(stand.frage, ergebnis, jetzt)
        faellig = stand.zustand.faellig_in(stand.frage, jetzt)
        if faellig is not None:
            naechste = faellig if naechste is None else min(naechste, faellig)
        return naechste

    def _rechne_ortsfrage(
        self, stand: OrtStand, lage: list[RaumLage], jetzt: datetime, start: bool
    ) -> float | None:
        """Eine Ortsfrage (frühere Ortsfragen sind schon gerechnet, wegen des Ausschlusses)."""
        o = stand.frage
        belegt = {r.raum: r.belegt for r in lage}
        naechste: float | None = None

        def frueher(w: float | None) -> None:
            nonlocal naechste
            if w is not None:
                naechste = w if naechste is None else min(naechste, w)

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
                p, warten = self.wert(b.quelle, b.bedingung, jetzt)
                frueher(warten)
                weg_bekannt = weg_bekannt or p is not None
                if p is not None and p > 0.5:
                    weg.append(OrtBeitrag(b.name, kantenbeitrag(p, b.punkte or 0.0)))
        hinweise: dict[str, list[OrtBeitrag]] = {}
        gruppen: dict[str, list[str | None]] = {}
        for h in self.regelwerk.orthinweise_fuer(o.id):
            p, warten = self.wert(h.quelle, h.bedingung, jetzt)
            frueher(warten)
            trifft: bool | None = None if p is None else p > 0.5
            for b in h.auch:
                zusatz, warten = self._bedingt(b, jetzt)
                frueher(warten)
                trifft = trifft and zusatz
            if trifft:
                hinweise.setdefault(h.raum, []).append(OrtBeitrag(h.name, kantenbeitrag(p, h.punkte)))
                gruppen.setdefault(h.raum, []).append(h.gruppe)
        for raum, liste in hinweise.items():
            zaehlt = staerkste_je_gruppe([(g, b.punkte) for g, b in zip(gruppen[raum], liste, strict=True)])
            hinweise[raum] = [b for b, z in zip(liste, zaehlt, strict=True) if z]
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
        return naechste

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
            p, warten = self.wert(h.quelle, h.bedingung, jetzt)
            trifft = None if p is None else p >= 0.5
            beitraege.append(Beitrag(h, trifft, kantenbeitrag(p, h.punkte, h.punkte_nein)))
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
        return rechne(frage, beitraege), naechste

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
        """Für den Dienst homebrain.frage und den Befehl „Warum?“ (auch für Merkmale)."""
        if (m := self.merkmale.get(frage_id)) is not None and frage_id not in self.stand:
            return {
                "merkmal": frage_id,
                "name": m.merkmal.name,
                "antwort": {True: "on", False: "off"}.get(m.wert, "unknown"),  # type: ignore[arg-type]
                "grund": m.grund,
            }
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
