"""KI-Dialog: mit einer KI ein Netz beginnen und verbessern.

Ohne Home Assistant. Hier entsteht der Text, der an die KI geht, und hier wird
ihre Antwort gelesen und in einen Entwurf des Regelwerks verwandelt. Die KI
sieht nur umgeschlüsselte Daten (siehe anonym.py). Übernommen wird nichts von
selbst: Der Entwurf geht wie jede Änderung durch Prüfung, Nachrechner und Verlauf.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from . import aenderungen as ae
from .anonym import Schluessel
from .klartext import klartext
from .regelwerk import Regelwerk

ANLEITUNG = """Du hilfst, ein Schlussnetz für ein Smart Home zu bauen und zu verbessern. Das Netz
beantwortet Fragen über das Haus (z. B. „Ist jemand in Raum r01?“) aus Sensoren. Es schaltet nichts.

So arbeitest du: Der Bewohner schreibt in Alltagssprache, ohne Fachbegriffe. Du baust daraus einen
fertigen, funktionierenden Vorschlag. Du zählst keine Probleme auf und stellst keine Fragen, die du
selbst beantworten kannst. Fehlt eine Angabe, triff die naheliegende Annahme, baue damit und nenne
die Annahme in einem Satz in der erklaerung („Angenommen: …; sag Bescheid, wenn nicht.“). Eine
rueckfrage stellst du nur, wenn ohne die Antwort gar nichts Sinnvolles zu bauen ist; auch dann
schlägst du schon vor, was geht. Was der Katalog nicht hergibt, baust du so gut es geht und schreibst
den Rest unter messpunkte_fehlen. Die erklaerung ist für einen Laien: kurz, in einfachen Worten, was
der Vorschlag tut und woran man es merkt, ohne Schlüssel aufzuzählen.

Keine Kreise: Ein Knoten darf nie, auch nicht über Umwege, auf sich selbst aufbauen. Bevor du eine
Kante von „schluss.A“ nach B legst, prüf im Netz, ob A schon (direkt oder über andere Knoten) von B
abhängt; dann such eine andere Quelle. Ein Baustein, der einen Kreis schlösse, wird abgelehnt.

Wozu das Netz da ist: Einzelne Sensoren irren oder fallen aus (ein Radar hält ein Tier für einen
Menschen, eine Zone bleibt belegt). Verlass dich deshalb nie auf einen einzigen Messwert. Stütze jede
Antwort auf mehrere unabhängige Signale, die einander ersetzen können: Was das eine Signal nicht sicher
weiß, sagt ein anderes (eine Zone, die ein Tier nicht erreicht; eine Kamera, die Mensch und Tier
unterscheidet; Bewegung anderswo, während das Tier nachweislich auf seinem Platz liegt). Für Zustände,
die bleiben, bis etwas Sicheres passiert (im Bett, daheim), nimm einen Zustandsknoten als Gedächtnis:
loslassen mit nach setzt ihn bei einem sicheren Ereignis, schwache Dauer-Signale ziehen nur langsam.

Alle Namen sind durch technische Schlüssel ersetzt: q001 = Sensor oder Gerät, r01 = Raum, p01 = Person,
f01 = Frage, o01 = Ortsfrage, z01 = Zustandsknoten, m01 = Merkmal, h01 = Kante, l01 = Kante zu einer
Ortsfrage, s01 = sonstiger Text. Verwende für Bestehendes genau diese Schlüssel. Frage nie nach echten
Namen. Neue Bausteine bekommen neue, sprechende Kennungen, die du selbst erfindest (klein, a-z, 0-9, _,
z. B. gaeste_kueche), ohne Personennamen und nie in der Form eines Schlüssels (h05, l02, f03 …).
Bestehende Kennungen lassen sich nicht ändern.

Der Sensorkatalog ist eine Tabelle, eine Zeile je Quelle, Spalten mit „|“ getrennt:
- bezeichnung: was die Quelle ist, in harmlosen Wörtern (z. B. „zone sofa“, „tür“, „bett“). Das ist
  dein wichtigster Hinweis, wofür sie taugt. Ist sie leer, schließe aus Art, Raum und Plattform und
  nenne die Annahme in der erklaerung.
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
- Zähler (etwa Personen in einem Raum oder einer Zone): mit zahl_ueber vergleichen („mehr als 1
  Person“ = zahl_ueber 1.5). Eine Summe über mehrere Sensoren gibt es nicht: Nimm die Zähler einzeln,
  eine Kante je Raum. Radar zählt Tiere oft mit: Gewicht dann vorsichtig, oder per nur_wenn nur,
  wenn das Tier nicht in diesem Raum ist.
- zustaende: Knoten mit mehreren Werten, erlaubten wege, tore (Weg nur offen, wenn Bedingung
  zutrifft), beobachtungen (trifft/sonst als Wahrscheinlichkeit), ursachen (verborgene
  Erklärung, warum ein Sensor täuscht). Ein Zustandsknoten ist ein Gedächtnis: Er merkt sich einen
  Wert, bis etwas dagegen spricht. loslassen sind Auslöser, die diese Erinnerung löschen (wird die
  Bedingung wahr, steht der Knoten auf „weiß nicht“ oder mit „nach“ auf einem Wert); verfall_s lässt
  sie ohne Bestätigung langsam verblassen. Beobachtungen, die nur etwas sagen, wenn sie anschlagen
  (Hundeplatz belegt), nicht gegen einen Wert zählen lassen, wenn sie schweigen.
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
gemeint ist oder welcher Zustand etwas bedeutet, nimm das Naheliegende und nenne es. Hältst du die Quelle für
ungeeignet, baue sie nicht ein und sage in der erklaerung ehrlich, warum.

So liest du das Netz: „name“ ist bei bestehenden Bausteinen nur eine Beschreibung in harmlosen
Wörtern (der echte Name bleibt im Haus); fehlt er, sagen dir Quelle und Kanten, was der Knoten
bedeutet. Felder, die fehlen, stehen auf ihrem Vorgabewert. Lass sie in deiner Antwort ebenfalls
weg: Die Länge deiner Antwort ist begrenzt, eine zu lange Antwort wird abgeschnitten und ist dann
verloren. Schlage deshalb je Runde höchstens etwa acht Bausteine vor und sage in der erklaerung,
was du in der nächsten Runde ergänzen würdest. Neuen Bausteinen gibst du einen kurzen „name“ in
einfachen Wörtern.

Das Gespräch geht über mehrere Runden. Steht über dem Netz „Entwurf“, dann ist das dein letzter
Vorschlag, noch nicht übernommen. Er enthält schon alles, was aus deinen Antworten angenommen
wurde: Ändere ihn weiter (aendern, entfernen, hinzufuegen), statt etwas noch einmal anzulegen.
Steht darunter „Fehler im Entwurf“, dann behebe zuerst genau diese Fehler, jeden einzeln, und
lasse alles andere, wie es ist: mit „aendern“ nur die falschen Felder, mit „entfernen“, was nicht
zu retten ist. Einen Fehler behebst du nicht, indem du denselben Vorschlag wiederholst. Nennt ein
Fehler eine doppelte Kennung, gib dem NEUEN Baustein eine andere Kennung (entfernen und mit neuer
Kennung hinzufuegen); Bestehendes bleibt, wie es ist.

Antworte NUR mit einem JSON-Objekt:
{"rueckfrage": "eine Frage an den Bewohner oder null",
 "erklaerung": "kurz und einfach: was du vorschlägst und warum",
 "hinzufuegen": {"merkmale": [], "fragen": [], "hinweise": [], "zustaende": [], "anker": [],
                 "gewohnheiten": [], "ortsfragen": [], "orthinweise": []},
 "aendern": [{"art": "hinweis", "id": "…", "felder": {}}],
 "entfernen": [{"art": "hinweis", "id": "…"}],
 "messpunkte_fehlen": ["welcher Sensor fehlt und wofür"]}
„art“ ist eines von: frage, hinweis, merkmal, zustand, anker, gewohnheit, ortsfrage, orthinweis.
Kein Text vor oder nach dem JSON, keine Kommentare. rueckfrage ist fast immer null: Baue lieber mit
einer genannten Annahme, als nichts vorzuschlagen."""

FOKUS_ANLEITUNG = """Der Bewohner hat den Knoten {fokus} eben neu angelegt. Er steht schon im Netz,
hat aber noch keine Kanten. Was er bedeuten soll, steht im Ziel. Baue genau diesen Knoten aus und
füge ihn ins Netz ein:
1. Woraus er schließt: bei einer Frage hinweise, bei einem Zustandsknoten beobachtungen (und, wo es
   passt, tore, loslassen und verfall_s). Nimm zuerst bestehende Knoten und Merkmale als Quelle
   („schluss.<id>“, „merkmal.<id>“), sonst Sensoren aus dem Katalog.
2. Wo er hingehört: Prüfe, welche bestehenden Knoten ihn als Quelle nutzen sollten, und schlage dafür
   höchstens drei Kanten vor (Quelle „schluss.{fokus}“). Ändere bestehende Knoten sonst nicht.
3. Einen anker, wenn es einen sicheren Moment gibt, an dem die Wahrheit feststeht.
Achtung Kreis: Ein Knoten, den du in Schritt 2 auf {fokus} aufbauen lässt, darf in Schritt 1 nicht
Quelle von {fokus} sein, auch nicht über Umwege. Entscheide dich je Knoten für eine Richtung.
Kennung und Namen von {fokus} bleiben, wie sie sind. Ändere den Knoten mit „aendern“, lege ihn
nicht neu an."""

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
    entwurf_fehler: list[str] | None = None,
    fokus: str | None = None,
) -> str:
    """Der ganze Text für die KI. Alle Teile sind schon umgeschlüsselt.

    `fokus`: Schlüssel eines eben angelegten Knotens; dann baut die KI nur ihn aus und fügt ihn ein.
    """

    def knapp(x: Any) -> str:
        return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

    teile = [ANLEITUNG, "## Ziel des Bewohners\n" + ziel.strip()]
    if fokus:
        teile.append("## Neuer Knoten\n" + FOKUS_ANLEITUNG.format(fokus=fokus))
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
        if ist_entwurf and entwurf_fehler:
            teile.append(
                "## Fehler im Entwurf (behebe genau diese, sonst lässt er sich nicht übernehmen)\n"
                + "\n".join(f"- {f}" for f in entwurf_fehler)
            )
    if auszug is not None:
        teile.append(
            "## Datenauszug (Prüfpunkte ohne Datum, Kennzahlen, Sensor-Gesundheit, Bewertung der Kanten, "
            "Kandidaten)\n" + knapp(auszug)
        )
    teile.append("## Schema des Regelwerks\n" + knapp(schema))
    return "\n\n".join(teile)


class AntwortFehler(ValueError):
    """Die Antwort der KI lässt sich nicht lesen. Der Text ist für den Bewohner gedacht."""


def _rette(text: str) -> dict[str, Any] | None:
    """Aus abgeschnittenem JSON den lesbaren Anfang holen: am letzten vollständigen Baustein schließen."""
    stapel: list[str] = []
    schnitte: list[tuple[int, str]] = []
    im_text = maske = False
    for i, c in enumerate(text):
        if im_text:
            if maske:
                maske = False
            elif c == "\\":
                maske = True
            elif c == '"':
                im_text = False
        elif c == '"':
            im_text = True
        elif c in "{[":
            stapel.append("}" if c == "{" else "]")
        elif c in "}]":
            if not stapel:
                break
            stapel.pop()
            schnitte.append((i + 1, "".join(reversed(stapel))))
    for ende, schluss in reversed(schnitte[-300:]):
        try:
            daten = json.loads(text[:ende] + schluss)
        except ValueError:
            continue
        if isinstance(daten, dict):
            return daten
    return None


def lies_antwort_genau(text: str) -> tuple[dict[str, Any], bool]:
    """Das JSON-Objekt aus der Antwort der KI holen (auch wenn Text oder ``` darum steht).

    Gibt (Objekt, abgeschnitten) zurück. Bricht die Antwort mittendrin ab (zu lang für den Dienst),
    wird der vollständige Anfang verwertet und „abgeschnitten“ gemeldet.
    """
    text = (text or "").strip()
    if not text:
        raise AntwortFehler("Die KI hat eine leere Antwort geschickt.")
    a = text.find("{")
    if a < 0:
        raise AntwortFehler(
            "Die KI hat mit Text statt mit einem Vorschlag geantwortet: „" + text[:200].strip() + "“"
        )
    try:
        daten = json.JSONDecoder().raw_decode(text[a:])[0]
    except ValueError:
        daten = _rette(text[a:])
        if daten is None:
            raise AntwortFehler(
                "Die Antwort der KI bricht mittendrin ab und ist nicht lesbar. Meist ist sie länger, "
                "als der KI-Dienst erlaubt."
            ) from None
        return daten, True
    if not isinstance(daten, dict):
        raise AntwortFehler("Die Antwort der KI ist kein JSON-Objekt.")
    return daten, False


def lies_antwort(text: str) -> dict[str, Any]:
    """Wie lies_antwort_genau, ohne die Auskunft, ob etwas abgeschnitten war."""
    return lies_antwort_genau(text)[0]


def _art(roh: Any) -> str:
    """Art eines Eintrags, auch wenn die KI den Namen der Liste („hinweise“) oder Großbuchstaben schreibt."""
    art = str(roh or "").strip().lower()
    return _LISTEN.get(art, art)


def baue_entwurf(
    regelwerk: dict[str, Any],
    antwort: dict[str, Any],
    schluessel: Schluessel,
    *,
    abgeschnitten: bool = False,
    namen: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Antwort der KI entschlüsseln und auf eine Kopie des Regelwerks anwenden.

    Jeder Baustein wird einzeln versucht: Was geht, kommt in den Entwurf, was nicht geht, steht
    unter „fehler“. So bleibt auch ein Vorschlag mit Fehlern eine Grundlage, die die KI in der
    nächsten Runde ausbessern kann. Gibt zurück: rueckfrage, erklaerung, entwurf (Regelwerk),
    aenderungen (Liste in Klartext), fehler, warnungen, messpunkte_fehlen, abgeschnitten.
    Gespeichert wird hier nichts.
    """
    fehler: list[str] = [
        f"Die KI nennt eine Quelle, die es nicht gibt: {q}" for q in schluessel.unbekannte_quellen(antwort)
    ]
    klar = schluessel.zurueck(antwort)
    entwurf = regelwerk
    aenderungen: list[dict[str, Any]] = []

    def versuche(aktion: str, art: str, kennung: str, tun: Any, *args: Any) -> bool:
        nonlocal entwurf
        try:
            neu = tun(entwurf, art, *args)[0]
            kreis = Regelwerk.from_dict(neu).reihenfolge()[1]  # der Entwurf muss lesbar bleiben
            if kreis and not Regelwerk.from_dict(entwurf).reihenfolge()[1]:
                # Gleich beim Einbauen ablehnen, nicht erst am Ende: Dieser Baustein schlösse einen Kreis.
                raise ae.AenderungFehler(
                    kreis[0]
                    .replace("Kreis im Netz", "würde einen Kreis bilden")
                    .replace(
                        "Eine der Verbindungen auf diesem Weg muss weg.",
                        "Lass diese Verbindung weg oder nimm eine Quelle, die nicht vom Ziel abhängt.",
                    )
                )
        except (ae.AenderungFehler, KeyError, TypeError, ValueError) as err:
            was = f"Feld {err} fehlt" if isinstance(err, KeyError) else str(err)
            fehler.append(f"{aktion} {art} {kennung!r}: {was}")
            return False
        eintrag = ae.finde(neu, art, kennung) or ae.finde(entwurf, art, kennung) or {}
        entwurf = neu
        aenderungen.append(
            {"aktion": aktion, "art": art, "id": kennung, "name": str(eintrag.get("name") or "")}
        )
        return True

    def gibt_es(art: str, kennung: str) -> dict[str, Any] | None:
        try:
            return ae.finde(entwurf, art, kennung)
        except ae.AenderungFehler:
            return None

    def aendere(art: str, kennung: str, felder: dict[str, Any], alt: dict[str, Any]) -> None:
        # Echte Namen kennt die KI nicht: Was der Bewohner benannt hat, benennt sie nicht um.
        felder = {
            k: v
            for k, v in felder.items()
            if k != "id" and not (k in ("name", "beschreibung") and alt.get(k))
        }
        versuche("aendern", art, kennung, ae.aendern, kennung, felder)

    def fuege_hinzu(art: str, e: dict[str, Any]) -> None:
        kennung = str(e["id"])
        if (alt := gibt_es(art, kennung)) is not None:  # schon da: Dann ist es eine Änderung
            aendere(art, kennung, e, alt)
            return
        if kennung in _alle_kennungen(entwurf):
            # Die Kennung gehört schon einem Eintrag anderer Art (etwa ein Schlüssel, den die KI ein zweites
            # Mal vergeben hat). Ein Endpunkt (Kante, Anker, Gewohnheit) bekommt still eine freie Kennung;
            # auf ihn zeigt nichts. Bei Knoten wäre das geraten: Das meldet der Fehler klar.
            if art not in _ENDPUNKTE:
                fehler.append(
                    f"hinzufuegen {art} {kennung!r}: Diese Kennung gehört schon einem anderen Eintrag. "
                    "Gib dem neuen Eintrag eine neue Kennung."
                )
                return
            kennung = _freie_kennung(entwurf, art)
            e = {**e, "id": kennung}
        if art in ("hinweis", "orthinweis", "merkmal", "gewohnheit"):
            e = {**e, "herkunft": "KI"}
        versuche("hinzufuegen", art, kennung, ae.hinzufuegen, e)

    neu = klar.get("hinzufuegen") or {}
    if isinstance(neu, list):  # [{"art": "hinweis", …}] statt nach Listen geordnet
        geordnet: dict[str, list[Any]] = {}
        for e in neu:
            art = _art(e.get("art")) if isinstance(e, dict) else ""
            geordnet.setdefault(ae.ARTEN.get(art, "?"), []).append(
                {k: v for k, v in e.items() if k != "art"} if art in ae.ARTEN else e
            )
        if geordnet.pop("?", None):
            fehler.append("hinzufügen: Eintrag ohne gültige Art")
        neu = geordnet
    if not isinstance(neu, dict):
        fehler.append("hinzufügen: muss ein Objekt mit Listen sein (fragen, hinweise …)")
        neu = {}
    for liste in _REIHENFOLGE:
        for e in neu.get(liste) or []:
            if not isinstance(e, dict) or "id" not in e:
                fehler.append(f"hinzufügen {liste}: Eintrag ohne Kennung")
                continue
            fuege_hinzu(_LISTEN[liste], e)
    for liste in neu:
        if liste not in _REIHENFOLGE and neu[liste]:
            fehler.append(f"hinzufügen: Liste {liste!r} gibt es nicht")
    for a in klar.get("aendern") or []:
        if not isinstance(a, dict):
            fehler.append("ändern: Eintrag ist kein Objekt")
            continue
        art, kennung = _art(a.get("art")), str(a.get("id", ""))
        felder = a.get("felder") if isinstance(a.get("felder"), dict) else {}
        if not felder:  # Felder direkt neben art und id
            felder = {k: v for k, v in a.items() if k not in ("art", "id", "felder")}
        alt = gibt_es(art, kennung)
        if alt is None and art in ae.ARTEN and kennung and felder:  # gibt es noch nicht: neu anlegen
            fuege_hinzu(art, {**felder, "id": kennung})
        else:
            aendere(art, kennung, felder, alt or {})
    for a in klar.get("entfernen") or []:
        if not isinstance(a, dict):
            fehler.append("entfernen: Eintrag ist kein Objekt")
            continue
        kennung = str(a.get("id", ""))
        versuche("entfernen", _art(a.get("art")), kennung, ae.entfernen, kennung)
    warnungen: list[str] = []
    if aenderungen:
        entwurf = _gruppiere_neue(entwurf, aenderungen)
        klartext(aenderungen, regelwerk, entwurf, namen)
        rw = Regelwerk.from_dict(entwurf)
        pruefung = rw.validate()
        fehler.extend(pruefung)
        if not pruefung:
            # Nur was diese Antwort berührt: Alte Doppelzählungen sind nicht Sache dieses Vorschlags.
            beruehrt = {f"{a['id']!r}" for a in aenderungen if a["art"] in ("hinweis", "orthinweis")}
            warnungen = [w for w in rw.warnungen() if any(k in w for k in beruehrt)]
            ohne_anker = [
                k for k in _neue_knoten(aenderungen) if not any(a.knoten == k and a.aktiv for a in rw.anker)
            ]
            warnungen.extend(
                f"Knoten {k!r} hat keinen sicheren Moment: Er lässt sich nicht messen" for k in ohne_anker
            )
    rueck = klar.get("rueckfrage")
    return {
        "rueckfrage": rueck if isinstance(rueck, str) and rueck.strip() else None,
        "erklaerung": str(klar.get("erklaerung") or ""),
        "entwurf": entwurf if aenderungen else None,
        "aenderungen": aenderungen,
        "fehler": fehler,
        "warnungen": warnungen,
        "messpunkte_fehlen": [str(x) for x in klar.get("messpunkte_fehlen") or [] if x],
        "abgeschnitten": abgeschnitten,
    }


_ENDPUNKTE = ("hinweis", "orthinweis", "anker", "gewohnheit")


def _gruppiere_neue(entwurf: dict[str, Any], aenderungen: list[dict[str, Any]]) -> dict[str, Any]:
    """Neue Kanten, die dieselbe Beobachtung wie eine andere Kante zählen, in eine gemeinsame Gruppe legen.

    Dann zählt nur die stärkere. Eine Kante, die die KI nicht angelegt hat, bleibt, wie sie ist:
    Bekommt sie keine Gruppe, bleibt es bei der Warnung.
    """
    neu = {(a["art"], a["id"]) for a in aenderungen if a["aktion"] == "hinzufuegen"}
    entwurf = copy.deepcopy(entwurf)

    def eintrag(k: tuple[str, str]) -> dict[str, Any]:
        return next(e for e in entwurf[ae.ARTEN[k[0]]] if str(e.get("id")) == k[1])

    for _ in range(50):  # jede Runde schließt mindestens ein Paar
        paar = next(
            (
                (a, b)
                for a, b, _g in Regelwerk.from_dict(entwurf).doppelte()
                if (a in neu and (b in neu or eintrag(b).get("gruppe")))
                or (b in neu and eintrag(a).get("gruppe"))
            ),
            None,
        )
        if paar is None:
            break
        a, b = eintrag(paar[0]), eintrag(paar[1])
        # Die Gruppe einer alten Kante gilt; sonst eine schon vergebene, sonst eine neue.
        alt = [e for e, k in ((a, paar[0]), (b, paar[1])) if k not in neu]
        gruppe = (alt[0] if alt else b).get("gruppe") or a.get("gruppe") or f"gleich_{b['id']}"
        for e, k in ((a, paar[0]), (b, paar[1])):
            if k in neu:
                e["gruppe"] = gruppe
    return entwurf


def _alle_kennungen(regelwerk: dict[str, Any]) -> set[str]:
    return {
        str(e.get("id"))
        for liste in ae.ARTEN.values()
        for e in regelwerk.get(liste) or []
        if isinstance(e, dict)
    }


def _freie_kennung(regelwerk: dict[str, Any], art: str) -> str:
    """Eine Kennung, die es im Regelwerk noch nicht gibt (ki_hinweis_1, ki_hinweis_2 …)."""
    da = _alle_kennungen(regelwerk)
    n = 1
    while f"ki_{art}_{n}" in da:
        n += 1
    return f"ki_{art}_{n}"


def _neue_knoten(aenderungen: list[dict[str, Any]]) -> list[str]:
    return [
        a["id"]
        for a in aenderungen
        if a["aktion"] == "hinzufuegen" and a["art"] in ("frage", "ortsfrage", "zustand")
    ]
