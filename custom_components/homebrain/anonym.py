"""Umschlüsseln für die KI: technische Schlüssel statt Namen und Kennungen.

Ohne Home Assistant. Alles, was an einen KI-Dienst geht (Regelwerk, Katalog,
Datenauszug), läuft hier durch. Grundsatz: Es geht nur hinaus, was ausdrücklich
als harmlos bekannt ist (Feldnamen des Formats, Zahlen, Uhrzeiten, eine feste
Liste technischer Zustände). Jeder andere Text wird zu einem Schlüssel. Die
Zuordnung bleibt im Speicher von Home Assistant und wird dort wieder eingesetzt.
"""

from __future__ import annotations

from dataclasses import MISSING, asdict, fields, is_dataclass
import re
from typing import Any

from . import regelwerk as rw
from .const import BEDINGUNGEN, DOMAIN, MERKMAL_ARTEN, ORT_ARTEN, ORT_GEWICHTE, TAGTYPEN
from .katalog import KATALOG_DOMAENEN, NUETZLICHE_ATTRIBUTE, Quelle
from .woerter import bezeichnung

# Zustände und feste Wörter des Formats, die nichts über Personen sagen
HARMLOS: frozenset[str] = frozenset(
    {
        "on", "off", "home", "not_home", "open", "closed", "opening", "closing", "locked", "unlocked",
        "unavailable", "unknown", "idle", "playing", "paused", "standby", "detected", "clear",
        "above_horizon", "below_horizon", "true", "false", "weg", "unbekannt", "von hand", "ki", "gelernt",
        "meldung", "besser", "schlechter", "gleich", "ruhiger", "unruhiger", "zahl", "zustand",
        # Zustände von Geräten, die etwas tun (Sprach-Box, Heizung, Sauger, Alarmanlage, Wetter …)
        "listening", "responding", "processing", "heat", "cool", "heat_cool", "auto", "dry", "fan_only",
        "heating", "cooling", "drying", "cleaning", "docked", "returning", "error", "buffering", "active",
        "armed_home", "armed_away", "armed_night", "armed_vacation", "armed_custom_bypass", "disarmed",
        "arming", "pending", "triggered", "charging", "discharging", "not_charging", "full", "mowing",
        "eco", "comfort", "boost", "sleep", "away", "none", "low", "medium", "high", "ok", "problem",
        "normal", "jammed", "locking", "unlocking", "connected", "disconnected", "sunny", "cloudy",
        "partlycloudy", "rainy", "snowy", "fog", "windy", "pouring", "lightning", "clear-night",
        *BEDINGUNGEN, *MERKMAL_ARTEN, *ORT_ARTEN, *TAGTYPEN, *NUETZLICHE_ATTRIBUTE,
    }
)  # fmt: skip
# Namen von Feldern und Kennzahlen (Schlüssel in Wörterbüchern), die bleiben dürfen
_KLASSEN = (
    rw.Regelwerk, rw.Frage, rw.Hinweis, rw.Bedingung, rw.Raum, rw.Bedingt, rw.Ortsfrage, rw.OrtHinweis,
    rw.Merkmal, rw.Anker, rw.Gewohnheit, rw.Tor, rw.Beobachtung, rw.Ursache, rw.Zustand, rw.Loslassen,
)  # fmt: skip
FELDNAMEN: frozenset[str] = frozenset(
    {f.name for k in _KLASSEN for f in fields(k)}
    | set(ORT_GEWICHTE)
    | {
        "art", "quelle", "bereich", "domaene", "geraeteklasse", "einheit", "zustaende", "attribute",
        "im_regelwerk", "nr", "abstand_s", "stunde", "vermutung", "sicherheit", "richtig", "treffer",
        "kanten", "anteile", "wechsel", "wechsel_pro_tag", "flattern", "zeitanteile", "unbekannt_anteil",
        "pruefpunkte", "treffer_anteil", "verzug_s", "verfuegbar", "alter_s", "widerspruch", "kante", "n",
        "falsch", "still", "anteil", "urteil", "treffer_mit", "treffer_ohne", "wechsel_mit", "wechsel_ohne",
        "zustand", "trifft_bei_wahr", "trifft_sonst", "vorschlag_punkte", "kennzahlen", "gesundheit",
        "bewertung", "ablation", "kandidaten", "tage", "on", "off", "aktuell", "bezeichnung", "plattform",
        "statistik", "trennt", "min", "max", "median", "p10", "p90", "meldungen",
    }
)  # fmt: skip
# Freitext, der nie hinausgeht (wird geleert)
FREITEXT: frozenset[str] = frozenset({"name", "beschreibung", "grund", "geaendert_von"})
_ENTITAET = re.compile(r"^[a-z_]+\.[a-z0-9_]+$")
_ZAHL_ZEIT = re.compile(r"^-?\d+([.,:]\d+)*$")
_SCHLUESSEL = re.compile(r"\b(q\d{3,4}|[a-z]\d{2,3})\b")
_PLATTFORM = re.compile(r"^[a-z0-9_]{2,40}$")
_EIGENE = (f"binary_sensor.{DOMAIN}_", f"sensor.{DOMAIN}_")


class Schluessel:
    """Zuordnung Klartext ↔ technischer Schlüssel (q001 Quelle, r01 Raum, f01 Frage …)."""

    def __init__(self) -> None:
        self.hin: dict[str, str] = {}
        self.her: dict[str, str] = {}
        self._zaehler: dict[str, int] = {}

    def gib(self, klartext: str, art: str) -> str:
        """Schlüssel für einen Klartext; derselbe Klartext bekommt immer denselben."""
        if klartext in self.hin:
            return self.hin[klartext]
        n = self._zaehler[art] = self._zaehler.get(art, 0) + 1
        s = f"q{n:03d}" if art == "q" else f"{art}{n:02d}"
        self.hin[klartext] = s
        self.her[s] = klartext
        return s

    # --- hinaus ------------------------------------------------------------------

    def text(self, s: str) -> str:
        """Ein Text für die KI: bekannter Schlüssel, harmloses Wort oder neuer Schlüssel."""
        if s in self.hin:
            return self.hin[s]
        if s == "" or s.lower() in HARMLOS or _ZAHL_ZEIT.match(s):
            return s
        if "." in s:
            vorn, hinten = s.split(".", 1)
            if vorn in ("merkmal", "schluss"):
                return f"{vorn}.{self.text(hinten)}"
            for eigen in _EIGENE:
                if s.startswith(eigen):
                    return eigen + self.text(s[len(eigen) :])
            if _ENTITAET.match(s):
                return self.gib(s, "q")
        return self.gib(s, "s")

    def wandle(self, x: Any) -> Any:
        """Beliebige Daten umschlüsseln (Wörterbuch-Schlüssel und Texte)."""
        if isinstance(x, dict):
            aus: dict[str, Any] = {}
            for k, v in x.items():
                if k in FREITEXT:
                    aus[k] = ""
                    continue
                k2 = self.hin.get(k) or (k if k in FELDNAMEN else self.text(str(k)))
                aus[k2] = self.wandle(v)
            return aus
        if isinstance(x, list):
            return [self.wandle(v) for v in x]
        if isinstance(x, str):
            return self.text(x)
        return x

    # --- zurück ------------------------------------------------------------------

    def klartext(self, s: str) -> str:
        if s in self.her:
            return self.her[s]
        if "." in s:
            vorn, hinten = s.split(".", 1)
            if vorn in ("merkmal", "schluss"):
                return f"{vorn}.{self.her.get(hinten, hinten)}"
            for eigen in _EIGENE:
                if s.startswith(eigen):
                    return eigen + self.her.get(s[len(eigen) :], s[len(eigen) :])
        return s

    def zurueck(self, x: Any) -> Any:
        """Antwort der KI: Schlüssel wieder durch Klartext ersetzen. Neues bleibt, wie es ist."""
        if isinstance(x, dict):
            aus: dict[str, Any] = {}
            for k, v in x.items():
                if k in FREITEXT and isinstance(v, str):  # im Fließtext einzelne Schlüssel ersetzen
                    aus[k] = _SCHLUESSEL.sub(lambda m: self.her.get(m.group(0), m.group(0)), v)
                else:
                    aus[self.her.get(k, k)] = self.zurueck(v)
            return aus
        if isinstance(x, list):
            return [self.zurueck(v) for v in x]
        if isinstance(x, str):
            return self.klartext(x)
        return x

    def unbekannte_quellen(self, x: Any) -> list[str]:
        """Platzhalter für Quellen, die die KI erfunden hat."""
        gefunden: set[str] = set()

        def suche(y: Any) -> None:
            if isinstance(y, dict):
                for v in y.values():
                    suche(v)
            elif isinstance(y, list):
                for v in y:
                    suche(v)
            elif isinstance(y, str) and re.fullmatch(r"q\d{3,4}|q_unbekannt", y) and y not in self.her:
                gefunden.add(y)

        suche(x)
        return sorted(gefunden)


def merke_regelwerk(s: Schluessel, daten: dict[str, Any]) -> None:
    """Alle Kennungen eines Regelwerks eintragen, damit sie sprechende Schlüssel-Arten bekommen."""
    for r in daten.get("raeume", []):
        s.gib(str(r["id"]), "r")
    for liste, art in (
        ("fragen", "f"), ("ortsfragen", "o"), ("zustaende", "z"), ("merkmale", "m"), ("hinweise", "h"),
        ("orthinweise", "l"), ("anker", "a"), ("gewohnheiten", "g"),
    ):  # fmt: skip
        for e in daten.get(liste, []):
            s.gib(str(e["id"]), art)
            if e.get("gruppe"):
                s.gib(str(e["gruppe"]), "x")
    for z in daten.get("zustaende", []):
        for w in z.get("werte", []):
            if str(w).lower() not in HARMLOS:
                s.gib(str(w), "w")
        for u in z.get("ursachen", []):
            s.gib(str(u["id"]), "u")
        for b in [*z.get("beobachtungen", []), *z.get("loslassen", [])]:
            s.gib(str(b["id"]), "b")


_LISTEN_KLASSEN: dict[str, Any] = {
    "fragen": rw.Frage, "hinweise": rw.Hinweis, "raeume": rw.Raum, "ortsfragen": rw.Ortsfrage,
    "orthinweise": rw.OrtHinweis, "merkmale": rw.Merkmal, "anker": rw.Anker, "gewohnheiten": rw.Gewohnheit,
    "zustaende": rw.Zustand,
}  # fmt: skip


def _vorgaben(klasse: Any) -> dict[str, Any]:
    """Feld → Vorgabewert einer Klasse des Regelwerks (so, wie er im Wörterbuch steht)."""
    aus: dict[str, Any] = {}
    for f in fields(klasse):
        if f.default is not MISSING:
            aus[f.name] = f.default
        elif f.default_factory is not MISSING:
            wert = f.default_factory()
            aus[f.name] = asdict(wert) if is_dataclass(wert) else wert
    return aus


_VORGABEN = {liste: _vorgaben(k) for liste, k in _LISTEN_KLASSEN.items()}
_VORGABEN_BEDINGUNG = _vorgaben(rw.Bedingung)


def ohne_vorgaben(daten: dict[str, Any]) -> dict[str, Any]:
    """Regelwerk knapper: Felder weglassen, die auf ihrem Vorgabewert stehen (spart der KI viel Text)."""

    def knapp(e: Any, vorgaben: dict[str, Any]) -> Any:
        if not isinstance(e, dict):
            return e
        aus = {}
        for k, v in e.items():
            if k != "id" and k in vorgaben and v == vorgaben[k]:
                continue
            if k == "bedingung":
                v = knapp(v, _VORGABEN_BEDINGUNG)
            elif k == "nur_wenn" and isinstance(v, list):
                v = [knapp(b, {}) for b in v]
            aus[k] = v
        return aus

    return {
        liste: [knapp(e, _VORGABEN[liste]) for e in wert]
        if liste in _VORGABEN and isinstance(wert, list)
        else wert
        for liste, wert in daten.items()
    }


def _benenne(s: Schluessel, klar: Any, anonym: Any, orte: dict[str, str], erlaubt: Any) -> None:
    """Statt der Namen harmlose Wörter eintragen; leeren Freitext ganz weglassen.

    Läuft durch Klartext und umgeschlüsselte Fassung zugleich. Aus Name und Kennung bleiben nur
    Wörter der Liste (siehe woerter.py), Räume und Personen werden zu Schlüsseln.
    """
    if isinstance(klar, list) and isinstance(anonym, list):
        for k, a in zip(klar, anonym, strict=False):
            _benenne(s, k, a, orte, erlaubt)
        return
    if not isinstance(klar, dict) or not isinstance(anonym, dict):
        return
    for feld in FREITEXT:
        if feld not in klar:
            continue
        worte = ""
        if feld == "name":
            worte = bezeichnung([str(klar.get("name") or ""), str(klar.get("id") or "")], orte, erlaubt)[0]
        if worte:
            anonym[feld] = worte
        else:
            anonym.pop(feld, None)
    for k, v in klar.items():
        if isinstance(v, (dict, list)):
            k2 = s.hin.get(k) or (k if k in FELDNAMEN else s.text(str(k)))
            _benenne(s, v, anonym.get(k2), orte, erlaubt)


def regelwerk_anonym(
    s: Schluessel,
    daten: dict[str, Any],
    orte: dict[str, str] | None = None,
    erlaubt: Any = (),
    *,
    knapp: bool = False,
) -> dict[str, Any]:
    """Das Regelwerk für die KI: Kennungen als Schlüssel, Namen nur als harmlose Wörter.

    Ohne die Wörter weiß die KI nicht, was ein Knoten bedeutet, und rät. `orte`: bekannte Räume
    und Personen → Schlüssel. `knapp`: Felder auf Vorgabewert weglassen.
    """
    merke_regelwerk(s, daten)
    if knapp:
        daten = ohne_vorgaben(daten)
    aus = s.wandle(daten)
    _benenne(s, daten, aus, orte or {}, erlaubt)
    return aus


def fehler_anonym(s: Schluessel, fehler: list[str]) -> list[str]:
    """Meldungen der Prüfung für die KI: Kennungen und Entitäten in Anführungszeichen umschlüsseln."""
    return [re.sub(r"'([^']*)'", lambda m: "'" + s.text(m.group(1)) + "'", f) for f in fehler]


def katalog_anonym(
    s: Schluessel,
    katalog: list[Quelle],
    namen: dict[str, str] | None = None,
    erlaubt: Any = (),
    weggelassen: dict[str, list[str]] | None = None,
) -> list[dict[str, Any]]:
    """Katalog für die KI: Quelle und Bereich als Schlüssel, statt des Namens nur harmlose Wörter.

    `namen`: bekannte Räume und Personen → Schlüssel. `erlaubt`: Wörter, die der Bewohner
    zusätzlich freigegeben hat. `weggelassen` (falls übergeben) sammelt je Quelle die Wörter,
    die nicht hinausgehen: nur für die eigene Oberfläche.
    """
    aus = []
    for q in katalog:
        if q.domaene not in KATALOG_DOMAENEN:
            continue
        if q.entity_id.startswith(_EIGENE) and not q.im_regelwerk:
            continue  # eigene Ausgaben: Dafür gibt es „schluss.<id>“, sonst entstehen versteckte Kreise
        bereich = s.gib(q.bereich, "r") if q.bereich else None
        worte, weg = bezeichnung([q.name, q.entity_id.split(".", 1)[1]], namen or {}, erlaubt)
        worte = " ".join(w for w in worte.split() if w != bereich)
        if weggelassen is not None:
            weggelassen[q.entity_id] = weg
        z = q.zustand
        zeigbar = z is not None and (z.lower() in HARMLOS or _ZAHL_ZEIT.match(z) or z in s.hin)
        aus.append(
            {
                "quelle": s.gib(q.entity_id, "q"),
                "bereich": bereich,
                "domaene": q.domaene,
                "geraeteklasse": q.geraeteklasse,
                "einheit": q.einheit,
                "zustaende": [s.text(z) for z in q.zustaende],
                "attribute": [a for a in q.attribute if a in NUETZLICHE_ATTRIBUTE],
                "im_regelwerk": q.im_regelwerk,
                "plattform": q.plattform
                if q.plattform and q.plattform != q.domaene and _PLATTFORM.match(q.plattform)
                else None,
                "bezeichnung": worte,
                "aktuell": s.text(z) if zeigbar else None,
            }
        )
    return aus


def pruefpunkte_anonym(
    s: Schluessel, pruefpunkte: list[dict[str, Any]], ortszeit: Any = None, hoechstens: int = 150
) -> list[dict[str, Any]]:
    """Datenauszug: sichere Momente ohne Datum. Nur Abstand, Stunde und Werktag/Wochenende."""
    from datetime import datetime

    lokal = ortszeit or (lambda t: t)
    aus: list[dict[str, Any]] = []
    erste: datetime | None = None
    for nr, p in enumerate(pruefpunkte[-hoechstens:], start=1):
        try:
            zeit = datetime.fromisoformat(p["zeit"])
        except (KeyError, TypeError, ValueError):
            continue
        erste = erste or zeit
        ort = lokal(zeit)
        knoten = p.get("knoten") or p.get("ortsfrage", "")
        aus.append(
            {
                "nr": nr,
                "abstand_s": round((zeit - erste).total_seconds()),
                "stunde": ort.hour,
                "tagtyp": "wochenende" if ort.weekday() >= 5 else "werktag",
                "knoten": s.text(str(knoten)),
                "vermutung": s.text(str(p.get("vermutung", ""))),
                "sicherheit": p.get("sicherheit"),
                "richtig": s.text(str(p.get("richtig", ""))),
                "treffer": p.get("vermutung") == p.get("richtig"),
                "kanten": s.wandle(p.get("kanten") or {}),
            }
        )
    return aus


def bereinige_text(s: Schluessel, text: str, namen: dict[str, str]) -> str:
    """Freitext des Nutzers: bekannte Namen (Personen, Räume, Geräte) durch Schlüssel ersetzen.

    `namen`: Name → Schlüssel. Längere Namen zuerst, Groß-/Kleinschreibung egal.
    """
    for name in sorted(namen, key=len, reverse=True):
        if len(name) < 3:
            continue
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", namen[name], text, flags=re.IGNORECASE)
    return text
