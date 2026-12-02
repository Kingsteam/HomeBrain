"""Nachrechner: ein Regelwerk über aufgezeichnete Meldungen laufen lassen.

Ohne Home Assistant. Damit lässt sich messen, ob eine Änderung am Regelwerk
wirklich besser ist, bevor sie gilt: gleiche Vergangenheit, zwei Regelwerke,
Kennzahlen nebeneinander. Wahrheit sind die sicheren Momente (Anker) und die
Rückmeldungen der Bewohner.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from .const import DOMAIN, ORT_UNBEKANNT
from .rechner import Netz
from .regelwerk import Regelwerk

KURZ_S = 120.0  # eine Antwort, die kürzer hält, zählt als Flattern
MAX_RECHNUNGEN = 500_000
EIGENE = (f"binary_sensor.{DOMAIN}_", f"sensor.{DOMAIN}_")


@dataclass
class Meldung:
    """Eine aufgezeichnete Zustandsmeldung einer Quelle."""

    zeit: datetime
    entity_id: str
    zustand: str
    attribute: dict[str, Any] = field(default_factory=dict)


@dataclass
class _Stand:
    """Sieht für den Rechenkern aus wie ein Zustand von Home Assistant."""

    state: str
    attributes: dict[str, Any]
    last_changed: datetime
    last_updated: datetime
    last_reported: datetime


@dataclass
class Lauf:
    """Ergebnis eines Nachrechnens."""

    start: datetime
    ende: datetime
    verlauf: dict[str, list[tuple[datetime, str]]]  # Knoten → (ab wann, Antwort)
    pruefpunkte: list[dict[str, Any]]
    rechnungen: int = 0
    abgebrochen: bool = False


def spiele(
    regelwerk: Regelwerk,
    meldungen: list[Meldung],
    start: datetime,
    ende: datetime,
    *,
    schritt_s: float = 60.0,
    wahrheit: list[dict[str, Any]] | None = None,
    ortszeit: Callable[[datetime], datetime] | None = None,
) -> Lauf:
    """Das Regelwerk von `start` bis `ende` über die Meldungen rechnen.

    `wahrheit`: Rückmeldungen als {"zeit": datetime, "knoten": …, "wert": …}; sie werden
    wie im Betrieb eingerechnet und als Prüfpunkte gezählt.
    """
    welt: dict[str, _Stand] = {}
    netz = Netz(regelwerk, welt.get, ortszeit)
    wechsel_quellen = set(regelwerk.raumwechsel)
    reihe = sorted((m for m in meldungen if not m.entity_id.startswith(EIGENE)), key=lambda m: m.zeit)
    wahr = sorted(wahrheit or [], key=lambda w: w["zeit"])
    i = j = 0

    def setze(m: Meldung, melden: bool) -> None:
        alt = welt.get(m.entity_id)
        seit = alt.last_changed if alt is not None and alt.state == m.zustand else m.zeit
        neu = _Stand(m.zustand, m.attribute, seit, m.zeit, m.zeit)
        welt[m.entity_id] = neu
        if melden and m.entity_id in wechsel_quellen:
            netz.raumwechsel(alt, neu, m.zeit)

    while i < len(reihe) and reihe[i].zeit <= start:
        setze(reihe[i], melden=False)
        i += 1
    while j < len(wahr) and wahr[j]["zeit"] <= start:
        j += 1

    lauf = Lauf(start, ende, {}, [])

    def merke(jetzt: datetime) -> None:
        for k in netz.sichtbare():
            antwort = netz._vermutung(k)[0]  # type: ignore[index]
            zeilen = lauf.verlauf.setdefault(k, [])
            if not zeilen or zeilen[-1][1] != antwort:
                zeilen.append((jetzt, antwort))
            # Die eigene Entität, falls ein Hinweis die stabile Antwort als Quelle nutzt
            art = "binary_sensor" if k in netz.stand else "sensor"
            eigen = f"{art}.{DOMAIN}_{k}"
            alt = welt.get(eigen)
            if alt is None or alt.state != antwort:
                welt[eigen] = _Stand(antwort, {}, jetzt, jetzt, jetzt)
            else:
                alt.last_updated = alt.last_reported = jetzt

    frist = netz.starte(start)
    merke(start)
    jetzt = start
    while True:
        naechste = [jetzt + timedelta(seconds=schritt_s)]
        if frist is not None:
            naechste.append(jetzt + timedelta(seconds=max(frist, 0.0) + 0.05))
        if i < len(reihe):
            naechste.append(reihe[i].zeit)
        if j < len(wahr):
            naechste.append(wahr[j]["zeit"])
        jetzt = max(min(naechste), jetzt + timedelta(milliseconds=1))
        if jetzt > ende:
            break
        if lauf.rechnungen >= MAX_RECHNUNGEN:
            lauf.abgebrochen = True
            break
        while i < len(reihe) and reihe[i].zeit <= jetzt:
            setze(reihe[i], melden=True)
            i += 1
        while j < len(wahr) and wahr[j]["zeit"] <= jetzt:
            eintrag = netz.bestaetige(str(wahr[j]["knoten"]), str(wahr[j]["wert"]), jetzt)
            if eintrag is not None:
                netz.pruefpunkte.append(eintrag)
            j += 1
        frist = netz.rechne_alles(jetzt)
        lauf.rechnungen += 1
        merke(jetzt)
    lauf.pruefpunkte = netz.pruefpunkte
    return lauf


def _abschnitte(zeilen: list[tuple[datetime, str]], ende: datetime) -> list[tuple[datetime, datetime, str]]:
    return [
        (ab, zeilen[n + 1][0] if n + 1 < len(zeilen) else ende, antwort)
        for n, (ab, antwort) in enumerate(zeilen)
    ]


def kennzahlen(lauf: Lauf) -> dict[str, dict[str, Any]]:
    """Je Knoten: wie oft die Antwort wechselt, wie oft sie an Prüfpunkten stimmt, wie spät sie ist."""
    dauer = max((lauf.ende - lauf.start).total_seconds(), 1.0)
    aus: dict[str, dict[str, Any]] = {}
    for knoten, zeilen in lauf.verlauf.items():
        teile = _abschnitte(zeilen, lauf.ende)
        zeit: dict[str, float] = {}
        for ab, bis, antwort in teile:
            zeit[antwort] = zeit.get(antwort, 0.0) + (bis - ab).total_seconds()
        punkte = [p for p in lauf.pruefpunkte if p["knoten"] == knoten]
        treffer = sum(1 for p in punkte if p["treffer"])
        verzug: list[float] = []
        for p in punkte:
            if p["treffer"]:
                continue
            wann = datetime.fromisoformat(p["zeit"])
            spaeter = next((ab for ab, _b, a in teile if ab >= wann and a == p["richtig"]), None)
            if spaeter is not None:
                verzug.append((spaeter - wann).total_seconds())
        wechsel = len(zeilen) - 1
        aus[knoten] = {
            "wechsel": wechsel,
            "wechsel_pro_tag": round(wechsel * 86400.0 / dauer, 1),
            "flattern": sum(1 for ab, bis, _a in teile[:-1] if (bis - ab).total_seconds() < KURZ_S),
            "zeitanteile": {a: round(s / dauer, 3) for a, s in sorted(zeit.items())},
            "unbekannt_anteil": round(zeit.get(ORT_UNBEKANNT, 0.0) / dauer, 3),
            "pruefpunkte": len(punkte),
            "treffer": treffer,
            "treffer_anteil": round(treffer / len(punkte), 3) if punkte else None,
            "verzug_s": round(sum(verzug) / len(verzug)) if verzug else None,
        }
    return aus


def vergleiche(alt: Lauf, neu: Lauf) -> dict[str, dict[str, Any]]:
    """Zwei Regelwerke über dieselbe Vergangenheit: Kennzahlen nebeneinander und ein Urteil."""
    ka, kn = kennzahlen(alt), kennzahlen(neu)
    dauer = max((alt.ende - alt.start).total_seconds(), 1.0)
    aus: dict[str, dict[str, Any]] = {}
    for knoten in sorted(set(ka) | set(kn)):
        a, n = ka.get(knoten), kn.get(knoten)
        zeile: dict[str, Any] = {"alt": a, "neu": n}
        if a is not None and n is not None:
            anders = 0.0
            ta, tn = _abschnitte(alt.verlauf[knoten], alt.ende), _abschnitte(neu.verlauf[knoten], neu.ende)
            for ab_a, bis_a, w_a in ta:
                for ab_n, bis_n, w_n in tn:
                    if w_a != w_n and (sekunden := (min(bis_a, bis_n) - max(ab_a, ab_n)).total_seconds()) > 0:
                        anders += sekunden
            zeile["anders_anteil"] = round(anders / dauer, 3)
            zeile["urteil"] = _urteil(a, n)
        aus[knoten] = zeile
    return aus


def _urteil(a: dict[str, Any], n: dict[str, Any]) -> str:
    """„besser“ nur, wenn es an Prüfpunkten nicht schlechter trifft und nicht mehr flattert."""
    if not a["pruefpunkte"] or not n["pruefpunkte"]:
        return "ohne Prüfpunkte nicht messbar"
    if n["treffer"] > a["treffer"] and n["wechsel"] <= a["wechsel"] * 1.2 + 2:
        return "besser"
    if n["treffer"] < a["treffer"]:
        return "schlechter"
    if n["wechsel"] < a["wechsel"] * 0.8 - 1:
        return "ruhiger"
    if n["wechsel"] > a["wechsel"] * 1.2 + 2:
        return "unruhiger"
    return "gleich"


def lerne_gewohnheiten(
    lauf: Lauf,
    knoten: str,
    *,
    ortszeit: Callable[[datetime], datetime] | None = None,
    min_tage: float = 7.0,
    raster_s: float = 300.0,
) -> list[dict[str, Any]]:
    """Aus dem Verlauf eines Knotens: wie oft galt welcher Wert zu welcher Stunde?

    Liefert Vorschläge für Gewohnheiten (nichts wird von selbst übernommen). Zu wenig
    Verlauf oder kein Tagesgang → kein Vorschlag.
    """
    zeilen = lauf.verlauf.get(knoten)
    if not zeilen or (lauf.ende - lauf.start).total_seconds() < min_tage * 86400:
        return []
    lokal = ortszeit or (lambda t: t)
    # zaehler[tagtyp][stunde][wert] = Zahl der Stichproben
    zaehler: dict[str, list[dict[str, int]]] = {t: [{} for _ in range(24)] for t in ("werktag", "wochenende")}
    for ab, bis, antwort in _abschnitte(zeilen, lauf.ende):
        t = ab
        while t < bis:
            ort = lokal(t)
            fach = zaehler["wochenende" if ort.weekday() >= 5 else "werktag"][ort.hour]
            fach[antwort] = fach.get(antwort, 0) + 1
            t += timedelta(seconds=raster_s)
    werte = {w for tag in zaehler.values() for fach in tag for w in fach} - {ORT_UNBEKANNT, "off"}
    aus = []
    for wert in sorted(werte):
        for tagtyp, tag in zaehler.items():
            if any(not fach for fach in tag):
                continue  # nicht jede Stunde gesehen
            stunden = [round(fach.get(wert, 0) / sum(fach.values()), 2) for fach in tag]
            if max(stunden) - min(stunden) < 0.3:
                continue  # kein Tagesgang: bringt nichts
            aus.append(
                {
                    "id": f"gw_{knoten}_{wert}_{tagtyp}"[:50].rstrip("_"),
                    "knoten": knoten,
                    "wert": wert,
                    "tagtyp": tagtyp,
                    "stunden": stunden,
                    "gewicht": 1.0,
                    "herkunft": "gelernt",
                }
            )
    return aus
