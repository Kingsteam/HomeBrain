"""Das Netz rechnen, ohne Home Assistant.

Der laufende Kern (core.py) und der Nachrechner (nachrechner.py) nutzen
dieselbe Rechnung: Hier wird nur gelesen (`lese(entity_id)` liefert einen
Zustand mit state, attributes, last_changed, last_updated) und gerechnet.
Zeit kommt immer von außen (`jetzt`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .const import (
    ATTR_NACH,
    ATTR_VON,
    GLEICHSTAND_ABSTAND,
    HALTEN_MAX_S,
    ORT_UNBEKANNT,
    ORT_WEG,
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
from .netz import MerkmalStand, Spur
from .ort import Gedaechtnis, OrtBeitrag, OrtErgebnis, OrtZustand, RaumLage, rechne_ort
from .regelwerk import Bedingt, Bedingung, Frage, Gewohnheit, Hinweis, Ortsfrage, Regelwerk, Zustand, verweis
from .sicherung import lade
from .zustand import ZustandFilter


def weich(zahl: float, grenze: float, unschaerfe: float, ueber: bool) -> float:
    """Unscharfer Vergleich: wie sehr liegt die Zahl über (oder unter) der Grenze? 0-1.

    Ohne Unschärfe hart (0 oder 1). Mit Unschärfe u steigt der Grad von
    grenze - u (0) über die Grenze (0,5) bis grenze + u (1) gleichmäßig an.
    """
    if unschaerfe <= 0:
        return float(zahl > grenze if ueber else zahl < grenze)
    grad = min(max((zahl - (grenze - unschaerfe)) / (2 * unschaerfe), 0.0), 1.0)
    return grad if ueber else 1.0 - grad


def pruefe_bedingung(bedingung: Bedingung, state: Any, jetzt: datetime) -> tuple[bool | None, float | None]:
    """Trifft die Bedingung zu? (Ja/Nein; bei unscharfen Vergleichen: eher ja)

    Gibt (Ergebnis, Sekunden bis zur nächsten Prüfung) zurück. Ergebnis None
    heißt „weiß nicht“ (Quelle fehlt oder ist nicht verfügbar).
    """
    grad, warten = grad_bedingung(bedingung, state, jetzt)
    return (None if grad is None else grad >= 0.5), warten


def grad_bedingung(
    bedingung: Bedingung, state: Any, jetzt: datetime, seit: datetime | None = None
) -> tuple[float | None, float | None]:
    """Wie sehr trifft die Bedingung zu (0-1)? Nur unscharfe Zahlen-Vergleiche liefern Zwischenwerte.

    `seit`: der Zustand gilt schon länger, als `last_changed` sagt (nach einem Neustart).
    """
    if state is None or str(state.state).lower() in UNBEKANNT:
        return None, None
    frist: float | None = None
    if bedingung.veraltet_nach_s > 0:
        gemeldet = getattr(state, "last_reported", None) or state.last_updated
        frist = bedingung.veraltet_nach_s - (jetzt - gemeldet).total_seconds()
        if frist <= 0:
            return None, None  # zu lange nichts gemeldet: weiß nicht
    trifft, warten = _pruefe(bedingung, state, jetzt, seit)
    if frist is not None:
        warten = frist + 1.0 if warten is None else min(warten, frist + 1.0)
    return trifft, warten


def _pruefe(
    bedingung: Bedingung, state: Any, jetzt: datetime, seit_alt: datetime | None = None
) -> tuple[float | None, float | None]:
    if bedingung.attribut:
        wert = state.attributes.get(bedingung.attribut)
        if wert is None or str(wert).lower() in UNBEKANNT:
            return None, None
        # Attribute haben keinen eigenen Zeitstempel: „seit“ zählt ab der letzten Aktualisierung.
        geaendert = state.last_updated
    else:
        wert = state.state
        geaendert = state.last_changed if seit_alt is None else min(seit_alt, state.last_changed)
    art = bedingung.art
    if art == "zustand_ist":
        grad = float(str(wert) == str(bedingung.wert))
    elif art == "zustand_nicht":
        grad = float(str(wert) != str(bedingung.wert))
    else:
        try:
            zahl = float(wert)
            grenze = float(bedingung.wert)
        except (TypeError, ValueError):
            return None, None
        grad = weich(zahl, grenze, bedingung.unschaerfe, art == "zahl_ueber")
    if grad < 0.5 or bedingung.seit_mindestens_s <= 0:
        return grad, None
    seit = (jetzt - geaendert).total_seconds()
    if seit >= bedingung.seit_mindestens_s:
        return grad, None
    return 0.0, bedingung.seit_mindestens_s - seit


def richtung(p: float | None, bedingung: Bedingung) -> float | None:
    """Wahrscheinlichkeit eines Ja/Nein-Knotens (Merkmal, Frage) durch die Bedingung lesen.

    zustand_ist on (oder ohne Wert) → p; off oder zustand_nicht on → 1 - p;
    zahl_ueber/zahl_unter vergleichen die Wahrscheinlichkeit in Prozent
    (→ 0 oder 1, mit Unschärfe ein weicher Übergang).
    """
    if p is None:
        return None
    if bedingung.art in ("zahl_ueber", "zahl_unter"):
        try:
            grenze = float(bedingung.wert)
        except (TypeError, ValueError):
            return None
        return weich(p * 100, grenze, bedingung.unschaerfe, bedingung.art == "zahl_ueber")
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
                    "id": b.hinweis.id,
                    "name": b.hinweis.name,
                    "quelle": b.hinweis.quelle,
                    "trifft_zu": b.trifft_zu,
                    "punkte": b.punkte,
                }
                | ({"ruht": b.ruht, "anteil": round(b.anteil, 2)} if b.hinweis.nur_wenn else {})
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


@dataclass
class ZustandStand:
    """Was ein Sensor über seinen Zustandsknoten wissen muss."""

    knoten: Zustand
    filter: ZustandFilter
    zustand: OrtZustand
    ergebnis: OrtErgebnis
    treffer: int = 0
    meldungen: int = 0

    @property
    def antwort(self) -> str:
        return self.zustand.antwort

    def attribute(self) -> dict[str, Any]:
        a = self.antwort
        anteile = self.ergebnis.wahrscheinlichkeiten
        return {
            "sicherheit": int(round(anteile.get(a, 0.0) * 20) * 5),
            "grund": self.filter.grund(a) if a in self.knoten.werte else self.filter.grund_unbekannt(),
            "seit": self.zustand.seit.isoformat(),
            "kandidaten": self.ergebnis.kandidaten({}),
            "ursachen": {
                u.id: int(round((self.filter.ursache(u.id) or 0.0) * 20) * 5) for u in self.knoten.ursachen
            },
            "rueckmeldungen": self.meldungen,
            "treffer": self.treffer,
        }


class Netz:
    """Hält das Regelwerk und den Stand aller Knoten und rechnet sie in fester Reihenfolge."""

    def __init__(
        self,
        regelwerk: Regelwerk,
        lese: Callable[[str], Any],
        ortszeit: Callable[[datetime], datetime] | None = None,
    ) -> None:
        self.regelwerk = regelwerk
        self.lese = lese
        self.ortszeit = ortszeit or (lambda t: t)
        self.zustaende: dict[str, ZustandStand] = {}
        self.pruefpunkte: list[dict[str, Any]] = []  # neue Prüfpunkte (holt der Kern ab)
        self._anker: dict[str, Spur] = {}
        # Sekunden, die eine Kante für bzw. gegen die Antwort ihres Knotens sprach
        self.kantenzeit: dict[str, list[float]] = {}
        self._zuletzt_gerechnet: datetime | None = None
        self.stand: dict[str, FragenStand] = {}
        self.orte: dict[str, OrtStand] = {}
        self.merkmale: dict[str, MerkmalStand] = {}
        self._raum_namen = {r.id: r.name for r in regelwerk.raeume}
        ordnung, _fehler = regelwerk.reihenfolge()
        aktiv = {("frage", f.id) for f in self.aktive_fragen}
        aktiv |= {("ortsfrage", o.id) for o in self.aktive_ortsfragen}
        aktiv |= {("merkmal", m.id) for m in regelwerk.merkmale if m.aktiv}
        aktiv |= {("zustand", z.id) for z in regelwerk.zustaende if z.aktiv}
        # Rechenreihenfolge: jeder Knoten nach seinen Quellen (Kreise lehnt validate() ab)
        self._ordnung = [n for n in ordnung if n in aktiv]
        kanten = regelwerk.kanten()
        # Quellen, deren „seit wann“ zählt: Home Assistant vergisst es bei jedem Neustart
        self.seit_quellen = {
            q
            for _n, _wo, q, b in kanten
            if b.seit_mindestens_s > 0 and not b.attribut and verweis(q)[0] == "entitaet"
        }
        self.seit_alt: dict[str, tuple[str, datetime]] = {}
        # Nach einem Neustart: Knoten mit übernommenem Stand warten kurz auf ihre Quellen
        self._weiter: set[tuple[str, str]] = set()
        self._wurzeln: dict[tuple[str, str], set[str]] = {}
        self.fehlte: set[str] = set()  # diese Quellen fehlten schon beim Sichern
        self.halten_bis: datetime | None = None

    @property
    def aktive_ortsfragen(self) -> list[Ortsfrage]:
        return [o for o in self.regelwerk.ortsfragen if o.aktiv]

    @property
    def aktive_fragen(self) -> list[Frage]:
        return [f for f in self.regelwerk.fragen if f.aktiv]

    def starte(self, jetzt: datetime, gesichert: Any = None) -> float | None:
        """Stand aller Knoten anlegen und das erste Mal rechnen (ohne Mindestdauer).

        `gesichert`: Stand vor dem Neustart (sicherung.sichere). Knoten, die ihn übernehmen,
        machen dort weiter, wo sie waren, statt neu zu beginnen.
        """
        leer_frage = Ergebnis(0.0, 0.5, False, [])
        for frage in self.aktive_fragen:
            zustand = Antwortzustand(antwort=False, seit=jetzt)
            self.stand[frage.id] = FragenStand(frage, zustand, leer_frage)
        for o in self.aktive_ortsfragen:
            leer = OrtErgebnis(ORT_UNBEKANNT, {}, {}, False)
            self.orte[o.id] = OrtStand(
                o, OrtZustand(ORT_UNBEKANNT, jetzt), leer, Gedaechtnis(), self._raum_namen
            )
        for m in self.regelwerk.merkmale:
            if m.aktiv:
                self.merkmale[m.id] = MerkmalStand(m)
        for z in self.regelwerk.zustaende:
            if z.aktiv:
                leer = OrtErgebnis(ORT_UNBEKANNT, {}, {}, True)
                self.zustaende[z.id] = ZustandStand(
                    z, ZustandFilter(z), OrtZustand(ORT_UNBEKANNT, jetzt), leer
                )
        for a in self.regelwerk.anker:
            if a.aktiv:
                self._anker[a.id] = Spur()
        if gesichert:
            self._weiter = lade(self, gesichert, jetzt)
            if self._weiter:
                self._wurzeln = self._wurzeln_je_knoten()
                self.halten_bis = jetzt + timedelta(seconds=HALTEN_MAX_S)
        return self.rechne_alles(jetzt, start=True)

    def _wurzeln_je_knoten(self) -> dict[tuple[str, str], set[str]]:
        """Je Knoten alle Entitäten, von denen er abhängt (auch über andere Knoten)."""
        aus: dict[tuple[str, str], set[str]] = {n: set() for n in self._ordnung}
        je_knoten: dict[tuple[str, str], list[str]] = {}
        for n, _wo, quelle, _b in self.regelwerk.kanten():
            je_knoten.setdefault(n, []).append(quelle)
        for n in self._ordnung:
            for quelle in je_knoten.get(n, []):
                art, ziel = verweis(quelle)
                if art == "entitaet":
                    aus[n].add(quelle)
                    continue
                for a in ("merkmal",) if art == "merkmal" else ("frage", "ortsfrage", "zustand"):
                    aus[n] |= aus.get((a, ziel), set())
            if n[0] == "ortsfrage":
                aus[n] |= {r.belegt for r in self.regelwerk.raeume}
        return aus

    def _noch_nicht_da(self, jetzt: datetime) -> set[str]:
        """Quellen, die vor dem Neustart da waren und noch fehlen (leer, sobald die Frist um ist)."""
        if self.halten_bis is None:
            return set()
        fehlt: set[str] = set()
        if jetzt < self.halten_bis:
            for q in set().union(*(self._wurzeln.get(n, set()) for n in self._weiter)) - self.fehlte:
                st = self.lese(q)
                if st is None or str(st.state).lower() in UNBEKANNT:
                    fehlt.add(q)
        if not fehlt:
            self.halten_bis = None
        return fehlt

    def seit_von(self, quelle: str, state: Any) -> datetime | None:
        """Seit wann der Zustand schon vor dem Neustart galt (None = nichts bekannt)."""
        alt = self.seit_alt.get(quelle)
        if alt is None or state is None or str(state.state) != alt[0]:
            return None
        return alt[1]

    def _seit_alt_pruefen(self) -> None:
        """Hat sich eine Quelle seit dem Neustart wirklich geändert, gilt wieder ihre eigene Zeit."""
        for quelle, (wert, _seit) in list(self.seit_alt.items()):
            st = self.lese(quelle)
            if st is None or str(st.state).lower() in UNBEKANNT:
                continue
            if str(st.state) != wert:
                del self.seit_alt[quelle]

    def quellen(self) -> set[str]:
        """Alle Entitäten, auf die das Netz hören muss."""
        q = set(self.regelwerk.quellen())
        if self.orte:
            q |= set(self.regelwerk.raumwechsel)
        return q

    def raumwechsel(self, alt: Any, neu: Any, jetzt: datetime) -> None:
        """Ein gemeldeter Weg von A nach B: wer zuletzt in A war, ist jetzt vermutlich in B."""
        if neu is None or str(neu.state).lower() in UNBEKANNT:
            return
        if alt is None or str(alt.state).lower() == "unavailable":
            return  # Quelle ist erst wieder da (Neustart): Das Ereignis ist alt
        if alt.state == neu.state:
            return  # nur Attribute geändert, kein neues Ereignis
        von, nach = neu.attributes.get(ATTR_VON), neu.attributes.get(ATTR_NACH)
        if not von or nach not in self._raum_namen:
            return
        for stand in self.orte.values():
            g = stand.gedaechtnis
            if stand.antwort == von or (g.raum == von and stand.antwort == ORT_UNBEKANNT):
                g.merke(nach, jetzt, stand.frage.gewichte.raumwechsel)

    def wert(
        self, quelle: str, bedingung: Bedingung, jetzt: datetime, voll: bool = False
    ) -> tuple[float | None, float | None]:
        """Wie sicher eine Quelle zutrifft (0-1, None = weiß nicht) und wann neu zu prüfen ist.

        `voll`: bei einer Frage die angezeigte Wahrscheinlichkeit samt Grundannahme nehmen
        (für Voraussetzungen: Dort wird nichts addiert, also zählt auch nichts doppelt).

        Entitäten und Merkmale liefern 0 oder 1 (unscharfe Zahlen-Vergleiche auch
        Zwischenwerte), Schlüsse (Fragen, Ortsfragen) ihre Wahrscheinlichkeit. Verweise zeigen
        immer auf Knoten, die in dieser Runde schon gerechnet sind (Reihenfolge aus Regelwerk.reihenfolge()).
        """
        art, ziel = verweis(quelle)
        if art == "entitaet":
            st = self.lese(quelle)
            return grad_bedingung(bedingung, st, jetzt, self.seit_von(quelle, st) if self.seit_alt else None)
        if art == "merkmal":
            m = self.merkmale.get(ziel)
            p = None if m is None or m.wert is None else float(m.wert)
            return richtung(p, bedingung), None
        if (stand := self.stand.get(ziel)) is not None:
            e = stand.ergebnis
            if not e.daten_ok:
                return None, None
            if voll or bedingung.art in ("zahl_ueber", "zahl_unter"):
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
        if (zs := self.zustaende.get(ziel)) is not None:
            if bedingung.attribut:  # verborgene Ursache des Knotens
                return richtung(zs.filter.ursache(bedingung.attribut), bedingung), None
            p = zs.filter.anteile().get(str(bedingung.wert), 0.0)
            return (1.0 - p if bedingung.art == "zustand_nicht" else p), None
        return None, None

    def _bedingt(self, b: Bedingt, jetzt: datetime) -> tuple[bool | None, float | None]:
        p, warten = self.wert(b.quelle, b.bedingung, jetzt)
        return (None if p is None else p >= 0.5), warten

    def _lage(self) -> list[RaumLage]:
        lage: list[RaumLage] = []
        for r in self.regelwerk.raeume:
            st = self.lese(r.belegt)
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

    def rechne_alles(self, jetzt: datetime, start: bool = False) -> float | None:
        """Das ganze Netz der Reihe nach: Merkmale, Fragen, Ortsfragen nach ihren Quellen.

        Gibt zurück, in wie vielen Sekunden spätestens neu zu rechnen ist (None = nur bei Änderung).
        """
        lage = self._lage() if self.orte else []
        if self.seit_alt:
            self._seit_alt_pruefen()
        naechste: float | None = self._pruefe_anker(jetzt, start)
        fehlt = self._noch_nicht_da(jetzt)
        if self.halten_bis is not None:
            rest = max((self.halten_bis - jetzt).total_seconds(), 0.0)
            naechste = rest if naechste is None else min(naechste, rest)
        erster = start
        for art, kennung in self._ordnung:
            weiter = (art, kennung) in self._weiter
            if weiter and fehlt and self._wurzeln[(art, kennung)] & fehlt:
                continue  # Quelle noch nicht zurück: Die Antwort von vor dem Neustart gilt weiter
            start = erster and not weiter
            if art == "merkmal":
                w = self._rechne_merkmal(self.merkmale[kennung], jetzt)
            elif art == "frage":
                w = self._rechne_frage(self.stand[kennung], jetzt, start)
            elif art == "zustand":
                w = self._rechne_zustand(self.zustaende[kennung], jetzt, start)
            else:
                w = self._rechne_ortsfrage(self.orte[kennung], lage, jetzt, start)
            if w is not None:
                naechste = w if naechste is None else min(naechste, w)
        self._zaehle_kantenzeit(jetzt)
        return naechste

    # --- sichere Momente (Anker) und Lerndaten -----------------------------------

    def schnappschuss(self, knoten: str) -> dict[str, Any]:
        """Alle Kanten-Werte eines Knotens in diesem Moment (Lerndaten)."""
        if (f := self.stand.get(knoten)) is not None:
            return {
                "punkte": round(f.ergebnis.punkte, 3),
                "kanten": {b.hinweis.id: round(b.punkte, 3) for b in f.ergebnis.beitraege if b.gezaehlt},
            }
        if (o := self.orte.get(knoten)) is not None:
            return {
                "anteile": {k: round(v, 3) for k, v in o.ergebnis.wahrscheinlichkeiten.items()},
                "kanten": {
                    raum: {b.name: round(b.punkte, 3) for b in teile}
                    for raum, teile in o.ergebnis.beitraege.items()
                    if teile
                },
            }
        if (z := self.zustaende.get(knoten)) is not None:
            return {
                "anteile": {k: round(v, 3) for k, v in z.filter.anteile().items()},
                "kanten": {k: v for k, v in z.filter.letzte.items() if v is not None},
            }
        return {}

    def _vermutung(self, knoten: str) -> tuple[str, float] | None:
        """Aktuelle Antwort eines Knotens als Text und ihre Sicherheit."""
        if (f := self.stand.get(knoten)) is not None:
            return ("on" if f.antwort else "off"), Antwortzustand.sicherheit(f.antwort, f.ergebnis)
        if (o := self.orte.get(knoten)) is not None:
            return o.antwort, o.ergebnis.sicherheit(o.antwort)
        if (z := self.zustaende.get(knoten)) is not None:
            return z.antwort, z.ergebnis.wahrscheinlichkeiten.get(z.antwort, 0.0)
        return None

    def bestaetige(
        self, knoten: str, wert: str, jetzt: datetime, quelle: str = "meldung", wirkt: bool = True
    ) -> dict[str, Any] | None:
        """Die Wahrheit eines Knotens steht fest: Prüfpunkt festhalten und (mit `wirkt`) einrechnen."""
        werte = self.regelwerk.werte_von(knoten)
        vermutung = self._vermutung(knoten)
        if werte is None or wert not in werte or vermutung is None:
            return None
        eintrag = {
            "zeit": jetzt.isoformat(),
            "knoten": knoten,
            "quelle": quelle,
            "vermutung": vermutung[0],
            "sicherheit": round(vermutung[1] * 100),
            "richtig": wert,
            "treffer": vermutung[0] == wert,
        } | self.schnappschuss(knoten)
        stand = self.orte.get(knoten) or self.zustaende.get(knoten)
        if stand is not None:
            stand.meldungen += 1
            stand.treffer += int(vermutung[0] == wert)
        if wirkt and (o := self.orte.get(knoten)) is not None:
            if wert == ORT_WEG:
                o.gedaechtnis = Gedaechtnis()
            else:
                o.gedaechtnis.bestaetigt(wert, jetzt, o.frage.gewichte.meldung)
        elif wirkt and (z := self.zustaende.get(knoten)) is not None:
            z.filter.bestaetige(wert)
        return eintrag

    def _pruefe_anker(self, jetzt: datetime, start: bool) -> float | None:
        """Sichere Momente: Wird ein Anker neu wahr, entsteht ein Prüfpunkt (vor dem Rechnen)."""
        naechste: float | None = None
        for a in self.regelwerk.anker:
            spur = self._anker.get(a.id)
            if spur is None:
                continue
            p, warten = self.wert(a.quelle, a.bedingung, jetzt)
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
            war = spur.zuletzt
            spur.merke(None if p is None else p >= 0.5, jetzt)
            if not start and war is False and spur.zuletzt is True:
                eintrag = self.bestaetige(a.knoten, a.wert, jetzt, quelle=f"anker:{a.id}", wirkt=a.wirkt)
                if eintrag is not None:
                    self.pruefpunkte.append(eintrag)
        return naechste

    def _zaehle_kantenzeit(self, jetzt: datetime) -> None:
        """Für die Sensor-Gesundheit: wie lange spricht eine Kante gegen die Antwort ihres Knotens?"""
        dt = 0.0 if self._zuletzt_gerechnet is None else (jetzt - self._zuletzt_gerechnet).total_seconds()
        self._zuletzt_gerechnet = jetzt
        if dt <= 0 or dt > 3600:
            return
        for f in self.stand.values():
            if not f.ergebnis.daten_ok:
                continue
            for b in f.ergebnis.beitraege:
                if b.punkte and b.ist_daten:
                    zeit = self.kantenzeit.setdefault(b.hinweis.id, [0.0, 0.0])
                    zeit[0 if (b.punkte > 0) == f.antwort else 1] += dt

    def gesundheit(self, jetzt: datetime) -> list[dict[str, Any]]:
        """Je Quelle: verfügbar, wie alt die letzte Meldung ist, wie oft sie der Antwort widerspricht."""
        je_quelle: dict[str, list[str]] = {}
        for h in self.regelwerk.hinweise:
            if h.aktiv and verweis(h.quelle)[0] == "entitaet":
                je_quelle.setdefault(h.quelle, []).append(h.id)
        aus = []
        for quelle in sorted(self.quellen()):
            st = self.lese(quelle)
            verfuegbar = st is not None and str(st.state).lower() not in UNBEKANNT
            gemeldet = None if st is None else (getattr(st, "last_reported", None) or st.last_updated)
            mit = sum(self.kantenzeit.get(k, [0.0, 0.0])[0] for k in je_quelle.get(quelle, []))
            gegen = sum(self.kantenzeit.get(k, [0.0, 0.0])[1] for k in je_quelle.get(quelle, []))
            aus.append(
                {
                    "quelle": quelle,
                    "verfuegbar": verfuegbar,
                    "alter_s": None if gemeldet is None else round((jetzt - gemeldet).total_seconds()),
                    "kanten": je_quelle.get(quelle, []),
                    "widerspruch": round(gegen / (mit + gegen), 2) if mit + gegen > 600 else None,
                }
            )
        return aus

    def _gewohnheit(self, g: Gewohnheit, jetzt: datetime) -> float | None:
        """Wahrscheinlichkeit laut Gewohnheit zu dieser Stunde (None = gilt heute nicht)."""
        lokal = self.ortszeit(jetzt)
        wochenende = lokal.weekday() >= 5
        if (g.tagtyp == "werktag" and wochenende) or (g.tagtyp == "wochenende" and not wochenende):
            return None
        return g.stunden[lokal.hour]

    def _rechne_zustand(self, stand: ZustandStand, jetzt: datetime, start: bool) -> float | None:
        z = stand.knoten
        tore = {
            (t.von, t.nach): self._bedingt(Bedingt(t.name, t.quelle, t.bedingung), jetzt)[0] for t in z.tore
        }
        beobachtungen = {b.id: self.wert(b.quelle, b.bedingung, jetzt)[0] for b in z.beobachtungen}
        loslassen = {
            x.id: self._bedingt(Bedingt(x.name, x.quelle, x.bedingung), jetzt)[0]
            for x in z.loslassen
            if x.aktiv
        }
        gewohnheiten = []
        for g in self.regelwerk.gewohnheiten_fuer(z.id):
            if (p := self._gewohnheit(g, jetzt)) is not None:
                gewohnheiten.append((g.wert, p, g.gewicht))
        stand.filter.schritt(jetzt, tore, beobachtungen, gewohnheiten, loslassen)
        anteile = stand.filter.anteile()
        ziel = max(anteile, key=anteile.__getitem__)
        # „Weiß nicht“, wenn kein Wert deutlich über dem Gleichstand liegt (bei zwei Werten
        # reicht sonst schon 50 %, und eine losgelassene Erinnerung bliebe beim alten Wert).
        if anteile[ziel] < max(z.min_wahrscheinlichkeit, 1.0 / len(z.werte) + GLEICHSTAND_ABSTAND):
            ziel = ORT_UNBEKANNT
        stand.ergebnis = OrtErgebnis(ziel, anteile, {}, True)
        stand.zustand.aktualisiere(
            stand.ergebnis, jetzt, 0.0 if start else z.mindestdauer_s, z.wechsel_abstand
        )
        faellig = stand.zustand.faellig_in(jetzt, z.mindestdauer_s)
        return z.takt_s if faellig is None else min(z.takt_s, faellig)

    def _rechne_merkmal(self, stand: MerkmalStand, jetzt: datetime) -> float | None:
        m = stand.merkmal
        if m.art == "uhrzeit":
            return stand.rechne([], jetzt, lokal=self.ortszeit(jetzt))
        teile = m.teile if m.art in ("mindestens", "folge") else [Bedingt(m.name, m.quelle, m.bedingung)]
        werte: list[bool | None] = []
        naechste: float | None = None
        for b in teile:
            trifft, warten = self._bedingt(b, jetzt)
            werte.append(trifft)
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
        ohne = [self._bedingt(b, jetzt)[0] for b in m.ohne]
        w = stand.rechne(werte, jetzt, ohne=ohne)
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
        for g in self.regelwerk.gewohnheiten_fuer(o.id):
            pg = self._gewohnheit(g, jetzt)
            if pg is None or pg <= 0.5:
                continue
            beitrag = OrtBeitrag(f"um diese Zeit üblich ({pg * 100:.0f} %)", kantenbeitrag(pg, g.gewicht))
            if g.wert == ORT_WEG:
                if weg is not None:
                    weg.append(beitrag)
            else:
                hinweise.setdefault(g.wert, []).append(beitrag)
        besetzt: dict[str, float] = {}
        anzahl: dict[str, int] = {}
        if o.ausschluss and not any(self._bedingt(b, jetzt)[0] for b in o.ausschluss_ausser):
            for andere in o.ausschluss:
                a = self.orte.get(andere)
                if a and a.antwort in belegt:
                    sicher = a.ergebnis.sicherheit(a.antwort)
                    if sicher >= o.gewichte.ausschluss_ab:
                        besetzt[a.antwort] = max(sicher, besetzt.get(a.antwort, 0.0))
                        anzahl[a.antwort] = anzahl.get(a.antwort, 0) + 1
            if o.gewichte.ueberzaehlig > 0:
                # Bilanz: Das Radar sieht mehr Figuren, als bekannte Bewohner dort sind.
                for r in lage:
                    if r.personen is not None and r.personen > anzahl.get(r.raum, 0) and r.belegt:
                        mehr = r.personen - anzahl.get(r.raum, 0)
                        text = f"{mehr} Figur(en) mehr als bekannte Bewohner"
                        hinweise.setdefault(r.raum, []).append(OrtBeitrag(text, o.gewichte.ueberzaehlig))
        e = rechne_ort(
            lage,
            hinweise,
            stand.gedaechtnis,
            jetzt,
            o.halbwertszeit_s,
            weg_grund,
            besetzt,
            anzahl,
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

    def ort_merken(self, ortsfrage_id: str, raum: str, zeit: datetime) -> bool:
        """Nach einem Neustart: der zuletzt angezeigte Raum ist das Gedächtnis."""
        stand = self.orte.get(ortsfrage_id)
        if stand is None or raum not in self._raum_namen or stand.gedaechtnis.raum:
            return False
        stand.gedaechtnis.merke(raum, zeit)
        return True

    def ort_bestaetigen(self, ortsfrage_id: str, raum: str, jetzt: datetime) -> dict[str, Any] | None:
        """Rückmeldung „ist gerade in diesem Raum“: festhalten und als starken Hinweis merken."""
        stand = self.orte.get(ortsfrage_id)
        if stand is None:
            return None
        kandidaten = stand.ergebnis.kandidaten(self._raum_namen)
        eintrag = self.bestaetige(ortsfrage_id, raum, jetzt)
        if eintrag is None:
            return None
        return eintrag | {"ortsfrage": ortsfrage_id, "kandidaten": kandidaten}

    def _rechne(self, frage: Frage, jetzt: datetime) -> tuple[Ergebnis, float | None]:
        """Rechnet eine Frage. Gibt auch zurück, wann ein „seit mindestens“ fällig wird."""
        beitraege: list[Beitrag] = []
        naechste: float | None = None
        for h in self.regelwerk.hinweise_fuer(frage.id):
            p, warten = self.wert(h.quelle, h.bedingung, jetzt)
            if warten is not None:
                naechste = warten if naechste is None else min(naechste, warten)
            trifft = None if p is None else p >= 0.5
            if not h.nur_wenn:
                beitraege.append(Beitrag(h, trifft, kantenbeitrag(p, h.punkte, h.punkte_nein)))
                continue
            # Voraussetzung: Die Kante zählt nur, soweit alle Voraussetzungen zutreffen.
            # „Weiß nicht“ bei einer Voraussetzung heißt: Die Kante ruht (nie ein Nein).
            anteil: float | None = 1.0
            for b in h.nur_wenn:
                v, warten = self.wert(b.quelle, b.bedingung, jetzt, voll=True)
                if warten is not None:
                    naechste = warten if naechste is None else min(naechste, warten)
                anteil = None if anteil is None or v is None else anteil * v
            ruht = anteil is None or anteil < 0.5
            punkte = (anteil or 0.0) * kantenbeitrag(p, h.punkte, h.punkte_nein)
            beitraege.append(Beitrag(h, None if ruht else trifft, punkte, anteil=anteil or 0.0, ruht=ruht))
        for g in self.regelwerk.gewohnheiten_fuer(frage.id):
            pg = self._gewohnheit(g, jetzt)
            if pg is None:
                continue
            if g.wert == "off":
                pg = 1.0 - pg
            name = f"um diese Zeit üblich ({pg * 100:.0f} %)"
            pseudo = Hinweis(g.id, frage.id, name, "", Bedingung("zustand_ist", "on"), g.gewicht)
            beitraege.append(Beitrag(pseudo, None, kantenbeitrag(pg, g.gewicht, -g.gewicht), ist_daten=False))
            naechste = 3600.0 if naechste is None else min(naechste, 3600.0)
        return rechne(frage, beitraege), naechste

    def sichtbare(self) -> list[str]:
        """Kennungen aller Knoten, die eine eigene Entität haben."""
        return [*self.stand, *self.orte, *self.zustaende]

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
        if zs := self.zustaende.get(frage_id):
            return {"frage": frage_id, "name": zs.knoten.name, "antwort": zs.antwort} | zs.attribute()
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
