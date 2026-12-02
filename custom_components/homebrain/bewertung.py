"""Messpunkte bewerten: Welche Kante trägt, welche schadet, welche Quelle fehlt?

Ohne Home Assistant. Maßstab sind die Prüfpunkte (sichere Momente): Dort steht
die Wahrheit fest, und zu jedem ist gespeichert, was jede Kante beigetragen hat.

Drei Blickwinkel:
1. `bewerte_kanten`: Sprach die Kante an den Prüfpunkten für die Wahrheit oder dagegen?
2. `ablation`: Was ändert sich im Nachrechner, wenn die Kante fehlt?
3. `kandidaten`: Welche noch nicht genutzte Quelle hätte die Wahrheit gut angezeigt?
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable
import contextlib
import copy
from datetime import datetime
import math
from typing import Any

from .const import UNBEKANNT
from .nachrechner import Meldung, kennzahlen, spiele
from .regelwerk import Regelwerk

MIN_PRUEFPUNKTE = 5


def _urteil(n: int, richtig: int, falsch: int) -> str:
    sprach = richtig + falsch
    if n < MIN_PRUEFPUNKTE:
        return "zu wenig Prüfpunkte"
    if sprach == 0:
        return "stumm"
    if sprach < 3:
        return "selten"
    anteil = richtig / sprach
    if anteil >= 0.75:
        return "trägt"
    if anteil <= 0.4:
        return "schadet"
    return "unsicher"


def bewerte_kanten(regelwerk: Regelwerk, pruefpunkte: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Je Kante: an wie vielen Prüfpunkten sprach sie für die Wahrheit, dagegen oder gar nicht?"""
    zeilen: dict[tuple[str, str], dict[str, Any]] = {}

    def zaehle(knoten: str, kante: str, art: str, wie: str) -> None:
        z = zeilen.setdefault(
            (knoten, kante),
            {"knoten": knoten, "kante": kante, "art": art, "n": 0, "richtig": 0, "falsch": 0, "still": 0},
        )
        z["n"] += 1
        z[wie] += 1

    for p in pruefpunkte:
        knoten, richtig, kanten = p.get("knoten", ""), p.get("richtig"), p.get("kanten")
        if not isinstance(kanten, dict):
            continue
        if regelwerk.frage(knoten):
            for h in regelwerk.hinweise_fuer(knoten):
                punkte = kanten.get(h.id) or 0.0
                wie = "still" if not punkte else "richtig" if (punkte > 0) == (richtig == "on") else "falsch"
                zaehle(knoten, h.id, "hinweis", wie)
        elif (z := regelwerk.zustand(knoten)) is not None:
            for bo in z.beobachtungen:
                wert = kanten.get(bo.id)
                spricht = wert is not None and wert >= 0.5
                wie = "still" if not spricht else "richtig" if bo.wert == richtig else "falsch"
                zaehle(knoten, bo.id, "beobachtung", wie)
        elif regelwerk.ortsfrage(knoten):
            for raum, teile in kanten.items():
                if not isinstance(teile, dict):
                    continue
                for name, punkte in teile.items():
                    wie = (
                        "still"
                        if not punkte
                        else "richtig"
                        if (punkte > 0) == (raum == richtig)
                        else "falsch"
                    )
                    zaehle(knoten, f"{raum}: {name}", "ort", wie)
    aus = []
    for z in zeilen.values():
        sprach = z["richtig"] + z["falsch"]
        z["anteil"] = round(z["richtig"] / sprach, 2) if sprach else None
        z["urteil"] = _urteil(z["n"], z["richtig"], z["falsch"])
        aus.append(z)
    return sorted(aus, key=lambda z: (z["knoten"], z["kante"]))


def _ohne(daten: dict[str, Any], art: str, kante: str, knoten: str) -> dict[str, Any] | None:
    """Kopie des Regelwerks, in der eine Kante abgeschaltet ist."""
    neu = copy.deepcopy(daten)
    if art == "hinweis":
        liste = [h for h in neu.get("hinweise", []) if h.get("id") == kante]
    elif art == "beobachtung":
        liste = [
            b
            for z in neu.get("zustaende", [])
            if z.get("id") == knoten
            for b in z.get("beobachtungen", [])
            if b.get("id") == kante
        ]
    else:
        return None
    if not liste:
        return None
    liste[0]["aktiv"] = False
    return neu


def ablation(
    daten: dict[str, Any],
    kanten: list[dict[str, Any]],
    meldungen: list[Meldung],
    start: datetime,
    ende: datetime,
    *,
    wahrheit: list[dict[str, Any]] | None = None,
    ortszeit: Callable[[datetime], datetime] | None = None,
    hoechstens: int = 20,
) -> list[dict[str, Any]]:
    """Jede Kante einmal weglassen und nachrechnen: Wird der Knoten schlechter, besser, gleich?"""
    basis = kennzahlen(
        spiele(Regelwerk.from_dict(daten), meldungen, start, ende, wahrheit=wahrheit, ortszeit=ortszeit)
    )
    aus = []
    for k in kanten[:hoechstens]:
        ohne = _ohne(daten, k["art"], k["kante"], k["knoten"])
        if ohne is None or k["knoten"] not in basis:
            continue
        rw = Regelwerk.from_dict(ohne)
        if rw.validate():
            continue
        neu = kennzahlen(spiele(rw, meldungen, start, ende, wahrheit=wahrheit, ortszeit=ortszeit)).get(
            k["knoten"]
        )
        alt = basis[k["knoten"]]
        if neu is None:
            continue
        if not alt["pruefpunkte"]:
            urteil = "ohne Prüfpunkte nicht messbar"
        elif neu["treffer"] < alt["treffer"]:
            urteil = "nötig"
        elif neu["treffer"] > alt["treffer"]:
            urteil = "schadet"
        elif neu["wechsel"] < alt["wechsel"] * 0.8 - 1:
            urteil = "macht unruhig"
        elif neu["wechsel"] > alt["wechsel"] * 1.2 + 1:
            urteil = "beruhigt"
        else:
            urteil = "entbehrlich"
        aus.append(
            {
                "knoten": k["knoten"],
                "kante": k["kante"],
                "art": k["art"],
                "treffer_mit": alt["treffer"],
                "treffer_ohne": neu["treffer"],
                "wechsel_mit": alt["wechsel"],
                "wechsel_ohne": neu["wechsel"],
                "urteil": urteil,
            }
        )
    return aus


def kandidaten(
    pruefpunkte: list[dict[str, Any]],
    meldungen: list[Meldung],
    benutzt: set[str],
    *,
    min_pruefpunkte: int = 8,
    min_abstand: float = 0.5,
    hoechstens: int = 30,
) -> list[dict[str, Any]]:
    """Noch nicht genutzte Quellen, deren Zustand an den Prüfpunkten gut zur Wahrheit passt.

    Für jede Quelle, jeden ihrer Zustände und jeden Wert eines Knotens: Wie oft lag der
    Zustand an, wenn der Wert stimmte (`trifft_bei_wahr`), und wie oft sonst (`trifft_sonst`)?
    Ein großer Abstand heißt: Diese Quelle trennt gut. Das ist ein Vorschlag zum Prüfen im
    Nachrechner, kein Beweis (wenige Prüfpunkte, Zufall möglich).
    """
    je_quelle: dict[str, list[Meldung]] = {}
    for m in sorted(meldungen, key=lambda m: m.zeit):
        if m.entity_id not in benutzt:
            je_quelle.setdefault(m.entity_id, []).append(m)
    je_knoten: dict[str, list[tuple[datetime, str]]] = {}
    for p in pruefpunkte:
        try:
            je_knoten.setdefault(p["knoten"], []).append(
                (datetime.fromisoformat(p["zeit"]), str(p["richtig"]))
            )
        except (KeyError, TypeError, ValueError):
            continue
    aus = []
    for knoten, punkte in je_knoten.items():
        if len(punkte) < min_pruefpunkte:
            continue
        werte = {w for _t, w in punkte}
        for quelle, reihe in je_quelle.items():
            zeiten = [m.zeit for m in reihe]
            lage = []
            for zeit, wahr in punkte:
                i = bisect_right(zeiten, zeit) - 1
                zustand = reihe[i].zustand if i >= 0 else None
                if zustand is not None and zustand.lower() not in UNBEKANNT:
                    lage.append((zustand, wahr))
            zustaende = {z for z, _w in lage}
            if len(lage) < min_pruefpunkte or not 2 <= len(zustaende) <= 6:
                continue  # immer gleich oder ein Messwert mit vielen Stufen
            for wert in werte:
                wahr = [z for z, w in lage if w == wert]
                sonst = [z for z, w in lage if w != wert]
                if len(wahr) < 3 or len(sonst) < 3:
                    continue
                for zustand in zustaende:
                    p1 = wahr.count(zustand) / len(wahr)
                    p0 = sonst.count(zustand) / len(sonst)
                    if p1 - p0 < min_abstand:
                        continue
                    staerke = math.log(min(max(p1, 0.05), 0.95) / min(max(p0, 0.05), 0.95))
                    aus.append(
                        {
                            "quelle": quelle,
                            "zustand": zustand,
                            "knoten": knoten,
                            "wert": wert,
                            "n": len(lage),
                            "trifft_bei_wahr": round(p1, 2),
                            "trifft_sonst": round(p0, 2),
                            "vorschlag_punkte": round(min(staerke, 5.0) * 2) / 2,
                        }
                    )
    aus.sort(key=lambda k: k["trifft_sonst"] - k["trifft_bei_wahr"])
    return aus[:hoechstens]


def quellen_statistik(meldungen: list[Meldung], start: datetime, ende: datetime) -> dict[str, dict[str, Any]]:
    """Was eine Quelle im Zeitraum getan hat: Messwert (Spanne) oder Zustände (Zeitanteile).

    Damit lässt sich beurteilen, ob eine vorgeschlagene Messgröße überhaupt etwas hergibt und
    wo bei einem Messwert eine sinnvolle Grenze liegt.
    """
    je: dict[str, list[Meldung]] = {}
    for m in sorted(meldungen, key=lambda m: m.zeit):
        je.setdefault(m.entity_id, []).append(m)
    tage = max((ende - start).total_seconds() / 86400, 1e-6)
    aus: dict[str, dict[str, Any]] = {}
    for quelle, reihe in je.items():
        dauer: dict[str, float] = {}
        zahlen: list[float] = []
        wechsel = 0
        for i, m in enumerate(reihe):
            bis = reihe[i + 1].zeit if i + 1 < len(reihe) else ende
            dauer[m.zustand] = dauer.get(m.zustand, 0.0) + max((bis - m.zeit).total_seconds(), 0.0)
            if i and m.zustand != reihe[i - 1].zustand:
                wechsel += 1
            with contextlib.suppress(TypeError, ValueError):
                zahlen.append(float(m.zustand))
        gesamt = sum(dauer.values()) or 1.0
        unbekannt = sum(d for z, d in dauer.items() if z.lower() in UNBEKANNT) / gesamt
        gueltig = [m for m in reihe if m.zustand.lower() not in UNBEKANNT]
        eintrag: dict[str, Any] = {
            "meldungen": len(reihe),
            "wechsel_pro_tag": round(wechsel / tage, 1),
            "unbekannt_anteil": round(unbekannt, 2),
        }
        if gueltig and len(zahlen) >= 0.8 * len(gueltig):
            zahlen.sort()

            def stelle(p: float, zahlen: list[float] = zahlen) -> float:
                return round(zahlen[min(int(p * len(zahlen)), len(zahlen) - 1)], 2)

            eintrag |= {
                "art": "zahl",
                "min": stelle(0),
                "p10": stelle(0.1),
                "median": stelle(0.5),
                "p90": stelle(0.9),
                "max": stelle(1),
            }
        else:
            oft = sorted(dauer.items(), key=lambda x: x[1], reverse=True)[:6]
            eintrag |= {"art": "zustand", "zeitanteile": {z: round(d / gesamt, 2) for z, d in oft}}
        aus[quelle] = eintrag
    return aus
