"""KI-Dialog: mit einer KI ein Netz beginnen und verbessern.

Ohne Home Assistant. Hier entsteht der Text, der an die KI geht, und hier wird
ihre Antwort gelesen und in einen Entwurf des Regelwerks verwandelt. Die KI
sieht nur umgeschlüsselte Daten (siehe anonym.py). Übernommen wird nichts von
selbst: Der Entwurf geht wie jede Änderung durch Prüfung, Nachrechner und Verlauf.
"""

from __future__ import annotations

import json
import re
from typing import Any

from . import aenderungen as ae
from .anonym import Schluessel
from .regelwerk import Regelwerk

ANLEITUNG = """Du hilfst, ein Schlussnetz für ein Smart Home zu bauen und zu verbessern. Das Netz
beantwortet Fragen über das Haus (z. B. „Ist jemand in Raum r01?“) aus Sensoren. Es schaltet nichts.

Alle Namen sind durch technische Schlüssel ersetzt: q001 = Sensor oder Gerät, r01 = Raum, p01 = Person,
f01 = Frage, o01 = Ortsfrage, z01 = Zustandsknoten, m01 = Merkmal, h01 = Kante, s01 = sonstiger Text.
Verwende für Bestehendes genau diese Schlüssel. Frage nie nach echten Namen. Neue Kennungen
erfindest du selbst (klein, a-z, 0-9, _), ohne Personennamen.

Der Sensorkatalog ist eine Tabelle, eine Zeile je Quelle, Spalten mit „|“ getrennt:
- bezeichnung: was die Quelle ist, in harmlosen Wörtern (z. B. „zone sofa“, „tür“, „bett“). Das ist
  dein wichtigster Hinweis, wofür sie taugt. Ist sie leer, weißt du nur Art und Raum: Dann frage den
  Bewohner, statt zu raten.
- plattform: von welcher Integration die Quelle kommt. Mehrere Quellen derselben Plattform im
  selben Raum sind oft Zonen oder Teile eines Geräts (z. B. Zonen eines Radars: Sofa, Tisch, Bett).
- aktuell: Zustand im Augenblick. zustaende: mögliche Zustände, wenn bekannt.
- attribute: Werte neben dem Zustand, die eine Bedingung mit „attribut“ prüfen kann.
- im_netz: „ja“, wenn das Netz die Quelle schon nutzt.
Auch Lampen, Schalter, Heizung, Medien und Sprach-Boxen stehen im Katalog: Ihr Zustand sagt oft
etwas über Menschen (Licht an, Fernseher spielt, Box hört zu). Gelesen wird nur, nie geschaltet.

Bausteine (Format siehe Schema):
- merkmale: Zwischensignale. Arten: bedingung (mit nachwirkung_s), mindestens (k von n in
  innerhalb_s), zaehler, folge (Muster: Schritte in Reihenfolge), uhrzeit.
- fragen + hinweise: Ja/Nein-Knoten. Jede Kante hat punkte (Quelle trifft zu) und punkte_nein
  (trifft nicht zu), jeweils -10 bis 10. 0 Punkte = 50 %, +3 = 95 %. Quelle ist ein Sensor,
  „merkmal.<id>“ oder „schluss.<id>“.
- Zahlen-Vergleiche (zahl_ueber, zahl_unter) dürfen unscharf sein: „unschaerfe“ macht aus der
  harten Grenze einen weichen Übergang (Grenze 20, Unschärfe 2: 18 zählt gar nicht, 20 halb,
  22 voll). Nimm das bei Messwerten, die um die Grenze schwanken (Helligkeit, Temperatur,
  Leistung, Signalstärke); als Unschärfe taugt etwa die übliche Schwankung des Sensors.
- zustaende: Knoten mit mehreren Werten, erlaubten wege, tore (Weg nur offen, wenn Bedingung
  zutrifft), beobachtungen (trifft/sonst als Wahrscheinlichkeit), ursachen (verborgene
  Erklärung, warum ein Sensor täuscht).
- anker: sichere Momente. Ein Ereignis, bei dem die Wahrheit eines Knotens feststeht.
- gewohnheiten: 24 Wahrscheinlichkeiten je Stunde.

Knoten bauen aufeinander auf. Das ist die Stärke des Netzes: Eine Frage nimmt die Antwort einer
anderen als Quelle („schluss.<id>“), ebenso Merkmale („merkmal.<id>“). Bei „schluss.<frage>“ mit
Bedingung zustand_ist „on“ trägt die Kante anteilig bei, je sicherer die andere Frage ist (das ist
der Normalfall); mit zahl_ueber/zahl_unter setzt du eine Schwelle auf ihre Wahrscheinlichkeit in
Prozent. Bei Ortsfrage und Zustandsknoten ist der Raum bzw. Wert der Wert der Bedingung.
Zerlege eine schwierige Frage in Stufen, statt alle Sensoren an einen Knoten zu
hängen: erst einfache Knoten nah am Sensor („jemand im Raum“, „Raum dunkel“, „Haus ruhig“), dann
Knoten, die daraus schließen („jemand schläft“ aus „im Bett“, „Raum dunkel“, „Haus ruhig“ und der
Tageszeit). Prüfe bei jeder Verbesserung zuerst, ob ein bestehender Knoten als Quelle taugt.
Nur keine Kreise: Ein Knoten darf nicht über Umwege auf sich selbst aufbauen.

Kanten mit Voraussetzung („nur_wenn“ an einem hinweis): Die Kante zählt nur, soweit eine andere
Quelle zutrifft, meist ein anderer Knoten („schluss.<id>“ oder „merkmal.<id>“). Damit sagst du:
„Erst wenn A gilt, ist Messpunkt B interessant; gilt A nicht, ist stattdessen C interessant“
(zweite Kante mit nur_wenn A = off). Die Kante trägt anteilig bei, je sicherer A ist; trifft A
nicht zu, ruht sie: keine Punkte, auch kein punkte_nein. Nutze das, statt denselben Sensor an
viele Knoten zu hängen oder Störfälle mit Gegenpunkten auszugleichen. Beispiele: Der Bettsensor
zählt für „schläft“ nur, wenn „daheim“ gilt; Bewegung im Flur zählt für „Einbruch“ nur, wenn
„niemand daheim“ gilt; ein Fernseher zählt für „sieht fern“ nur, wenn „sitzt auf dem Sofa“ gilt.
Ein Knoten, dessen Kanten alle ruhen können, braucht zusätzlich eine Kante ohne Voraussetzung
(oft „schluss.<A>“ selbst mit punkte_nein), sonst weiß er dann nichts.

So wählst du Messpunkte:
1. Jeder Knoten braucht mindestens zwei unabhängige Quellen, die verschiedene Dinge messen.
2. Zwei Kanten, die auf demselben Sensor beruhen, bekommen dieselbe „gruppe“.
3. Zu jedem Knoten gehört mindestens ein anker, sonst lässt sich nichts messen. Findest du im
   Katalog keinen, sage das unter „messpunkte_fehlen“ und schlage vor, was fehlt.
4. Setze punkte vorsichtig (1 bis 3). Feiner wird später mit dem Nachrechner eingestellt.
5. Sensoren, die oft ausfallen oder oft widersprechen (siehe Datenauszug), ersetzen oder
   schwächer gewichten. Kanten mit Urteil „schadet“ oder „stumm“ entfernen oder umbauen.
6. Kandidaten aus dem Datenauszug nur vorschlagen, wenn sie auch fachlich Sinn ergeben.
7. Keine Kreise. Lieber klare Knoten in Stufen als ein Knoten mit sehr vielen Kanten: Das Netz
   soll wenige, gut begründete Verbindungen haben. Mehr als etwa fünf Sensoren an einem Knoten
   sind ein Zeichen, dass ein Zwischenknoten oder eine Voraussetzung (nur_wenn) fehlt.
8. Nimm nur Quellen aus dem Katalog. Suche zuerst im Raum, um den es geht, und lies die
   bezeichnung: Eine Zone am Sofa sagt mehr über „sitzt jemand“ als die Anwesenheit im ganzen Raum.

Messpunkte, die der Bewohner vorschlägt (Abschnitt „Vom Bewohner vorgeschlagene Messpunkte“):
Er kennt sein Haus. Baue jede vorgeschlagene Quelle als Kante, Merkmal oder Beobachtung in den
Knoten ein, den er meint. Die Statistik dort zeigt, was die Quelle in den letzten Tagen getan hat:
Bei einem Messwert wählst du die Grenze aus der Spanne (min, p10, median, p90, max) und setzt eine
unschaerfe; bei Zuständen nimmst du den Zustand, der zur Aussage passt. „trennt“ zeigt, falls
vorhanden, wie gut die Quelle an sicheren Momenten zur Wahrheit passte. Ist unklar, welcher Knoten
gemeint ist oder welcher Zustand etwas bedeutet, stelle eine rueckfrage. Hältst du die Quelle für
ungeeignet, baue sie nicht ein und sage in der erklaerung ehrlich, warum.

Das Gespräch geht über mehrere Runden. Steht über dem Netz „Entwurf“, dann ist das dein letzter
Vorschlag, noch nicht übernommen: Ändere ihn weiter (aendern, entfernen, hinzufuegen), statt alles
neu anzulegen. Meldet das Gespräch Fehler zu deinem Vorschlag, behebe genau diese.

Antworte NUR mit einem JSON-Objekt:
{"rueckfrage": "eine Frage an den Bewohner oder null",
 "erklaerung": "kurz und einfach: was du vorschlägst und warum",
 "hinzufuegen": {"merkmale": [], "fragen": [], "hinweise": [], "zustaende": [], "anker": [],
                 "gewohnheiten": [], "ortsfragen": [], "orthinweise": []},
 "aendern": [{"art": "hinweis", "id": "…", "felder": {}}],
 "entfernen": [{"art": "hinweis", "id": "…"}],
 "messpunkte_fehlen": ["welcher Sensor fehlt und wofür"]}
Ist noch etwas unklar, stelle eine rueckfrage und lasse die Listen leer."""

KATALOG_SPALTEN = (
    "quelle", "bereich", "domaene", "geraeteklasse", "plattform", "bezeichnung", "einheit", "aktuell",
    "zustaende", "attribute", "im_netz",
)  # fmt: skip


def katalog_tabelle(katalog: list[dict[str, Any]]) -> str:
    """Der umgeschlüsselte Katalog als knappe Tabelle: nach Raum geordnet, eine Zeile je Quelle."""

    def zelle(q: dict[str, Any], spalte: str) -> str:
        if spalte == "im_netz":
            return "ja" if q.get("im_regelwerk") else ""
        wert = q.get(spalte)
        if isinstance(wert, list):
            return "" if wert == ["on", "off"] else ",".join(str(x) for x in wert)
        return "" if wert is None else str(wert).replace("|", "/")

    geordnet = sorted(katalog, key=lambda q: (q.get("bereich") or "~", q.get("domaene") or "", q["quelle"]))
    return "\n".join(
        ["|".join(KATALOG_SPALTEN), *("|".join(zelle(q, sp) for sp in KATALOG_SPALTEN) for q in geordnet)]
    )


_LISTEN = {v: k for k, v in ae.ARTEN.items()}  # Liste im Regelwerk → Art
# Reihenfolge beim Hinzufügen: erst, worauf andere zeigen
_REIHENFOLGE = (
    "raeume", "merkmale", "fragen", "ortsfragen", "zustaende", "hinweise", "orthinweise", "anker",
    "gewohnheiten",
)  # fmt: skip


def baue_anfrage(
    ziel: str,
    dialog: list[dict[str, str]],
    katalog: list[dict[str, Any]],
    schema: dict[str, Any],
    netz: dict[str, Any] | None = None,
    auszug: dict[str, Any] | None = None,
    *,
    vorschlaege: list[dict[str, Any]] | None = None,
    ist_entwurf: bool = False,
) -> str:
    """Der ganze Text für die KI. Alle Teile sind schon umgeschlüsselt."""

    def knapp(x: Any) -> str:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

    teile = [ANLEITUNG, "## Ziel des Bewohners\n" + ziel.strip()]
    if dialog:
        zeilen = [
            f"{'Bewohner' if d.get('rolle') == 'nutzer' else 'Du'}: {d.get('text', '').strip()}"
            for d in dialog
        ]
        teile.append("## Bisheriges Gespräch\n" + "\n".join(zeilen))
    if vorschlaege:
        teile.append("## Vom Bewohner vorgeschlagene Messpunkte\n" + "\n".join(knapp(v) for v in vorschlaege))
    teile.append("## Sensorkatalog\n" + katalog_tabelle(katalog))
    if netz is not None:
        titel = (
            "## Entwurf (dein letzter Vorschlag, noch nicht übernommen)"
            if ist_entwurf
            else "## Bestehendes Netz"
        )
        teile.append(titel + "\n" + knapp(netz))
    if auszug is not None:
        teile.append(
            "## Datenauszug (Prüfpunkte ohne Datum, Kennzahlen, Sensor-Gesundheit, Bewertung der Kanten, "
            "Kandidaten)\n" + knapp(auszug)
        )
    teile.append("## Schema des Regelwerks\n" + knapp(schema))
    return "\n\n".join(teile)


def lies_antwort(text: str) -> dict[str, Any]:
    """Das JSON-Objekt aus der Antwort der KI holen (auch wenn Text oder ``` darum steht)."""
    text = text.strip()
    if (m := re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)) is not None:
        text = m.group(1)
    else:
        a, b = text.find("{"), text.rfind("}")
        if a < 0 or b <= a:
            raise ValueError("Die Antwort enthält kein JSON-Objekt")
        text = text[a : b + 1]
    daten = json.loads(text)
    if not isinstance(daten, dict):
        raise ValueError("Die Antwort ist kein JSON-Objekt")
    return daten


def baue_entwurf(
    regelwerk: dict[str, Any], antwort: dict[str, Any], schluessel: Schluessel
) -> dict[str, Any]:
    """Antwort der KI entschlüsseln und auf eine Kopie des Regelwerks anwenden.

    Gibt zurück: rueckfrage, erklaerung, entwurf (Regelwerk), aenderungen (Liste in Klartext),
    fehler (was nicht ging), warnungen, messpunkte_fehlen. Gespeichert wird hier nichts.
    """
    fehler: list[str] = [
        f"Die KI nennt eine Quelle, die es nicht gibt: {q}" for q in schluessel.unbekannte_quellen(antwort)
    ]
    klar = schluessel.zurueck(antwort)
    entwurf = regelwerk
    aenderungen: list[dict[str, Any]] = []

    def versuche(aktion: str, art: str, kennung: str, tun: Any, *args: Any) -> None:
        nonlocal entwurf
        try:
            entwurf = tun(entwurf, art, *args)[0]
            aenderungen.append({"aktion": aktion, "art": art, "id": kennung})
        except (ae.AenderungFehler, KeyError, TypeError, ValueError) as err:
            fehler.append(f"{aktion} {art} {kennung!r}: {err}")

    neu = klar.get("hinzufuegen") or {}
    for liste in _REIHENFOLGE:
        for e in neu.get(liste) or []:
            if not isinstance(e, dict) or "id" not in e:
                fehler.append(f"hinzufügen {liste}: Eintrag ohne Kennung")
                continue
            if liste in ("hinweise", "orthinweise", "merkmale", "gewohnheiten"):
                e = {**e, "herkunft": "KI"}
            versuche("hinzufuegen", _LISTEN[liste], str(e["id"]), ae.hinzufuegen, e)
    for a in klar.get("aendern") or []:
        kennung = str(a.get("id", ""))
        versuche("aendern", str(a.get("art", "")), kennung, ae.aendern, kennung, a.get("felder") or {})
    for a in klar.get("entfernen") or []:
        kennung = str(a.get("id", ""))
        versuche("entfernen", str(a.get("art", "")), kennung, ae.entfernen, kennung)
    warnungen: list[str] = []
    if aenderungen:
        try:
            rw = Regelwerk.from_dict(entwurf)
            pruefung = rw.validate()
            fehler.extend(pruefung)
            if not pruefung:
                warnungen = rw.warnungen()
                ohne_anker = [
                    k
                    for k in _neue_knoten(aenderungen)
                    if not any(a.knoten == k and a.aktiv for a in rw.anker)
                ]
                warnungen.extend(
                    f"Knoten {k!r} hat keinen sicheren Moment: Er lässt sich nicht messen" for k in ohne_anker
                )
        except (KeyError, TypeError, ValueError) as err:
            fehler.append(f"Entwurf unlesbar: {err}")
    rueck = klar.get("rueckfrage")
    return {
        "rueckfrage": rueck if isinstance(rueck, str) and rueck.strip() else None,
        "erklaerung": str(klar.get("erklaerung") or ""),
        "entwurf": entwurf if aenderungen else None,
        "aenderungen": aenderungen,
        "fehler": fehler,
        "warnungen": warnungen,
        "messpunkte_fehlen": [str(x) for x in klar.get("messpunkte_fehlen") or []],
    }


def _neue_knoten(aenderungen: list[dict[str, Any]]) -> list[str]:
    return [
        a["id"]
        for a in aenderungen
        if a["aktion"] == "hinzufuegen" and a["art"] in ("frage", "ortsfrage", "zustand")
    ]
