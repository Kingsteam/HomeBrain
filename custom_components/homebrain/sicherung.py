"""Den Stand des Netzes festhalten und nach einem Neustart zurückholen.

Ohne Home Assistant. `sichere` macht aus dem Stand aller Knoten ein einfaches
Wörterbuch (JSON), `lade` legt es in ein frisch angelegtes Netz zurück.

- Zeitstempel bleiben echt: Nachwirkung, Zeitfenster und Verblassen laufen während
  des Neustarts weiter.
- Jeder Knoten wird einzeln geprüft. Passt seine Bauart nicht mehr (anderes
  Regelwerk) oder ist der Eintrag beschädigt, beginnt nur dieser Knoten neu.
- Erinnerungen (Merkmale, Zustandsknoten, letzter Raum) gelten bis `STAND_MAX_S`,
  angezeigte Antworten nur nach einer kurzen Auszeit (`AUSZEIT_KURZ_S`).
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
import hashlib
import json
from typing import TYPE_CHECKING, Any

from .const import AUSZEIT_KURZ_S, MAX_ZAEHLER, ORT_UNBEKANNT, ORT_WEG, STAND_FORMAT, STAND_MAX_S, UNBEKANNT
from .engine import Ergebnis, wahrscheinlichkeit
from .netz import MerkmalStand, Spur
from .ort import Gedaechtnis, OrtErgebnis
from .regelwerk import Bedingung, Merkmal, Zustand

if TYPE_CHECKING:
    from .rechner import FragenStand, Netz, OrtStand, ZustandStand

Knoten = tuple[str, str]


def _zeit(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat()


def _lies_zeit(text: Any, jetzt: datetime) -> datetime | None:
    """Zeitstempel lesen; nie in der Zukunft (Uhr verstellt), immer mit Zeitzone."""
    if text is None:
        return None
    t = datetime.fromisoformat(str(text))
    if t.tzinfo is None:
        raise ValueError("Zeitstempel ohne Zeitzone")
    return min(t, jetzt)


def _bedingung(b: Bedingung) -> list[Any]:
    return [b.art, str(b.wert), b.seit_mindestens_s, b.attribut]


def bauart(knoten: Merkmal | Zustand) -> str:
    """Kurzzeichen dafür, was ein Knoten beobachtet: Ändert es sich, passt die Erinnerung nicht mehr."""
    if isinstance(knoten, Zustand):
        teile: list[Any] = [knoten.werte, [u.id for u in knoten.ursachen]]
    elif knoten.art in ("mindestens", "folge"):
        teile = [knoten.art, [[b.quelle, _bedingung(b.bedingung)] for b in knoten.teile]]
    else:
        teile = [knoten.art, knoten.quelle, _bedingung(knoten.bedingung)]
    return hashlib.sha256(json.dumps(teile, sort_keys=True).encode()).hexdigest()[:12]


# --- sichern ---------------------------------------------------------------------


def _merkmal(m: MerkmalStand) -> dict[str, Any]:
    return {
        "bauart": bauart(m.merkmal),
        "wert": m.wert,
        "grund": m.grund,
        "spuren": [
            {"wahr_bis": _zeit(s.wahr_bis), "anstiege": [_zeit(t) for t in s.anstiege]} for s in m.spuren
        ],
        "stufe": m.stufe,
        "stufe_zeit": _zeit(m.stufe_zeit),
        "erkannt": _zeit(m.erkannt),
        "neu_noetig": m.neu_noetig,
    }


def _frage(f: FragenStand) -> dict[str, Any]:
    e = f.ergebnis
    return {
        "antwort": f.antwort,
        "seit": _zeit(f.zustand.seit),
        "punkte": e.punkte,
        "daten_ok": e.daten_ok,
        "grund": e.grund(f.frage, f.antwort),
    }


def _ort(o: OrtStand) -> dict[str, Any]:
    g, e = o.gedaechtnis, o.ergebnis
    return {
        "antwort": o.antwort,
        "seit": _zeit(o.zustand.seit),
        "raum": g.raum,
        "raum_zeit": _zeit(g.zeit),
        "raum_punkte": g.punkte,
        "ziel": e.ziel,
        "anteile": e.wahrscheinlichkeiten,
        "daten_ok": e.daten_ok,
        "weg_grund": e.weg_grund,
    }


def _zustand(z: ZustandStand) -> dict[str, Any]:
    f = z.filter
    return {
        "bauart": bauart(z.knoten),
        "antwort": z.antwort,
        "seit": _zeit(z.zustand.seit),
        "p": [[w, list(u), v] for (w, u), v in f.p.items()],
        "zeit": _zeit(f.zeit),
        "letzte": f.letzte,
        "letzte_los": f.letzte_los,
        "gruende": f.gruende,
        "losgelassen": None if f.losgelassen is None else [f.losgelassen[0], _zeit(f.losgelassen[1])],
    }


def _unbekannt(state: Any) -> bool:
    return state is None or str(state.state).lower() in UNBEKANNT


def sichere(netz: Netz, jetzt: datetime) -> dict[str, Any]:
    """Der ganze Stand als JSON-taugliches Wörterbuch."""
    seit: dict[str, list[Any]] = {}
    for quelle in netz.seit_quellen:
        st = netz.lese(quelle)
        if not _unbekannt(st):
            seit[quelle] = [st.state, _zeit(netz.seit_von(quelle, st) or st.last_changed)]
    return {
        "format": STAND_FORMAT,
        "zeit": _zeit(jetzt),
        "merkmale": {k: _merkmal(m) for k, m in netz.merkmale.items() if m.merkmal.art != "uhrzeit"},
        "fragen": {k: _frage(f) for k, f in netz.stand.items()},
        "orte": {k: _ort(o) for k, o in netz.orte.items()},
        "zustaende": {k: _zustand(z) for k, z in netz.zustaende.items()},
        "seit": seit,
        "fehlte": sorted(q for q in netz.quellen() if _unbekannt(netz.lese(q))),
        "kantenzeit": {k: [round(x, 1) for x in v] for k, v in netz.kantenzeit.items()},
    }


# --- laden -----------------------------------------------------------------------


def _lade_merkmal(m: MerkmalStand, d: dict[str, Any], jetzt: datetime) -> bool:
    if d["bauart"] != bauart(m.merkmal):
        return False
    neu = MerkmalStand(m.merkmal, wert=d["wert"], grund=str(d["grund"]))
    for s in d["spuren"]:
        anstiege = deque((_lies_zeit(t, jetzt) for t in s["anstiege"]), maxlen=MAX_ZAEHLER)
        # `zuletzt` bleibt „weiß nicht“: Was während der Auszeit geschah, hat niemand gesehen. So
        # verlängert ein Neustart keine Nachwirkung und zählt nicht als neues Ereignis.
        neu.spuren.append(Spur(None, _lies_zeit(s["wahr_bis"], jetzt), anstiege))
    neu.stufe = min(int(d["stufe"]), max(len(m.merkmal.teile) - 1, 0))
    neu.stufe_zeit = _lies_zeit(d["stufe_zeit"], jetzt)
    if neu.stufe_zeit is None:
        neu.stufe = 0
    neu.erkannt = _lies_zeit(d["erkannt"], jetzt)
    neu.neu_noetig = bool(d["neu_noetig"])
    m.__dict__.update(neu.__dict__)
    return True


def _lade_frage(f: FragenStand, d: dict[str, Any], jetzt: datetime) -> bool:
    seit = _lies_zeit(d["seit"], jetzt) or jetzt
    punkte = float(d["punkte"])
    ergebnis = Ergebnis(
        punkte, wahrscheinlichkeit(punkte), bool(d["daten_ok"]), [], grund_fest=str(d["grund"])
    )
    f.zustand.antwort, f.zustand.seit, f.ergebnis = bool(d["antwort"]), seit, ergebnis
    return True


def _lade_ort(o: OrtStand, d: dict[str, Any], jetzt: datetime, raeume: set[str], kurz: bool) -> bool:
    if (raum := d["raum"]) in raeume and (zeit := _lies_zeit(d["raum_zeit"], jetzt)) is not None:
        o.gedaechtnis = Gedaechtnis(raum, zeit, float(d["raum_punkte"]))
    erlaubt = raeume | {ORT_WEG, ORT_UNBEKANNT}
    anteile = {str(k): float(v) for k, v in d["anteile"].items()}
    if not kurz or d["antwort"] not in erlaubt or not set(anteile) <= erlaubt:
        return False
    seit = _lies_zeit(d["seit"], jetzt) or jetzt
    o.ergebnis = OrtErgebnis(str(d["ziel"]), anteile, {}, bool(d["daten_ok"]), str(d["weg_grund"]))
    o.zustand.antwort, o.zustand.seit = str(d["antwort"]), seit
    return True


def _lade_zustand(z: ZustandStand, d: dict[str, Any], jetzt: datetime, kurz: bool) -> bool:
    f = z.filter
    if d["bauart"] != bauart(z.knoten):
        return False
    p = {(str(w), tuple(bool(x) for x in u)): float(v) for w, u, v in d["p"]}
    zeit = _lies_zeit(d["zeit"], jetzt)
    if set(p) != set(f.p) or zeit is None or not all(0.0 <= v <= 1.0 for v in p.values()):
        return False
    los = d["losgelassen"]
    losgelassen = None if los is None else (str(los[0]), _lies_zeit(los[1], jetzt) or jetzt)
    seit = _lies_zeit(d["seit"], jetzt) or jetzt
    letzte, letzte_los, gruende = dict(d["letzte"]), dict(d["letzte_los"]), dict(d["gruende"])
    f.p, f.zeit, f.letzte, f.letzte_los = p, zeit, letzte, letzte_los
    f.gruende, f.losgelassen = gruende, losgelassen
    if not kurz or d["antwort"] not in {*z.knoten.werte, ORT_UNBEKANNT}:
        return False
    anteile = f.anteile()
    z.ergebnis = OrtErgebnis(str(d["antwort"]), anteile, {}, True)
    z.zustand.antwort, z.zustand.seit = str(d["antwort"]), seit
    return True


def lade(netz: Netz, daten: Any, jetzt: datetime) -> set[Knoten]:
    """Stand in ein frisch angelegtes Netz legen.

    Gibt die Knoten zurück, deren Antwort weiter gilt (kurze Auszeit, gleiche Bauart).
    """
    weiter: set[Knoten] = set()
    try:
        if daten["format"] != STAND_FORMAT:
            return weiter
        zeit = datetime.fromisoformat(daten["zeit"])
        auszeit = max((jetzt - zeit).total_seconds(), 0.0)
    except (KeyError, TypeError, ValueError):
        return weiter
    if auszeit > STAND_MAX_S:
        return weiter
    kurz = auszeit <= AUSZEIT_KURZ_S
    raeume = {r.id for r in netz.regelwerk.raeume}

    def je_knoten(art: str, abschnitt: str, staende: dict[str, Any], laden: Any) -> None:
        eintraege = daten.get(abschnitt)
        for kennung, stand in staende.items():
            try:
                if laden(stand, eintraege[kennung]) and kurz:
                    weiter.add((art, kennung))
            except (AttributeError, KeyError, IndexError, TypeError, ValueError):
                continue  # neu im Netz oder beschädigt: dieser Knoten beginnt von vorn

    je_knoten("merkmal", "merkmale", netz.merkmale, lambda s, d: _lade_merkmal(s, d, jetzt))
    je_knoten("zustand", "zustaende", netz.zustaende, lambda s, d: _lade_zustand(s, d, jetzt, kurz))
    je_knoten("ortsfrage", "orte", netz.orte, lambda s, d: _lade_ort(s, d, jetzt, raeume, kurz))
    if kurz:
        je_knoten("frage", "fragen", netz.stand, lambda s, d: _lade_frage(s, d, jetzt))
        try:
            netz.seit_alt = {
                str(q): (str(wert), t)
                for q, (wert, text) in daten["seit"].items()
                if q in netz.seit_quellen and (t := _lies_zeit(text, jetzt)) is not None
            }
            netz.fehlte = {str(q) for q in daten["fehlte"]}
        except (AttributeError, KeyError, TypeError, ValueError):
            netz.seit_alt, netz.fehlte = {}, set()
    try:
        kanten = {h.id for h in netz.regelwerk.hinweise}
        netz.kantenzeit = {
            k: [float(mit), float(gegen)] for k, (mit, gegen) in daten["kantenzeit"].items() if k in kanten
        }
    except (AttributeError, KeyError, TypeError, ValueError):
        netz.kantenzeit = {}
    return weiter
