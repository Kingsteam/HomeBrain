"""Bezeichnung einer Quelle für die KI: nur harmlose Wörter.

Ohne Home Assistant. Die KI muss wissen, WAS ein Sensor misst („Zone Sofa“,
„Tür“, „Bett“), sonst rät sie. Der Name einer Quelle kann aber Persönliches
enthalten. Deshalb gilt wie überall beim Umschlüsseln: Hinaus geht nur, was
ausdrücklich als harmlos bekannt ist. Aus Name und Kennung bleiben die Wörter
der Liste unten (Möbel, Geräte, Messgrößen), bekannte Räume und Personen werden
zu Schlüsseln, alles andere fällt weg. Wohnräume stehen bewusst nicht in der
Liste: Ein Raum ist für die KI immer nur ein Schlüssel. Eigene Wörter (etwa Namen von Zonen)
kann der Bewohner in der Oberfläche zusätzlich erlauben.
"""

from __future__ import annotations

from collections.abc import Iterable
import re

MAX_WOERTER_JE_QUELLE = 8
MAX_EIGENE_WOERTER = 200

_LISTE = """
zone bereich raum zimmer ecke platz seite mitte rand links rechts oben unten vorne hinten innen aussen
nord sud ost west gross klein neu alt haupt neben
sofa couch sessel stuhl hocker bank tisch esstisch schreibtisch couchtisch nachttisch arbeitsplatz
bett bettrand kopfteil matratze kissen decke schrank kasten regal kommode garderobe spiegel teppich
tür türe tor fenster dachfenster balkontür terrassentür haustür eingangstür kellertür garagentor
eingang ausgang durchgang treppe stiege stufe gang flur diele vorraum vorzimmer windfang
dusche wanne badewanne waschbecken keller dachboden garage carport werkstatt
garten terrasse balkon hof einfahrt auffahrt zaun gartentor pool teich gartenhaus schuppen
herd ofen backofen kochfeld dunstabzug abzug kühlschrank gefrierschrank geschirrspüler spüle
kaffeemaschine wasserkocher mikrowelle toaster mixer waschmaschine trockner bügeleisen staubsauger
saugroboter roboter mähroboter rasenmäher
licht lampe leuchte stehlampe deckenlampe tischlampe nachtlicht spot strahler lichtleiste streifen
led dimmer schalter taster taste knopf steckdose stecker zwischenstecker relais aktor
rollo rolladen rollladen jalousie raffstore markise vorhang gardine beschattung lamelle
heizung heizkörper thermostat ventil fussbodenheizung kamin kaminofen pelletofen boiler therme
wärmepumpe klima klimaanlage lüftung lüfter ventilator luftreiniger luftbefeuchter entfeuchter
fernseher tv bildschirm monitor beamer leinwand lautsprecher box soundbar radio verstärker receiver
konsole spielkonsole computer pc rechner laptop notebook tablet tab handy telefon smartphone uhr watch
drucker router switch repeater server nas kamera cam klingel türklingel gegensprechanlage
sprachassistent assistent satellit assist voice mikrofon wecker ladegerät ladestation wallbox auto
fahrrad roller
sensor melder fühler messer zähler kontakt radar präsenz anwesenheit belegung belegt bewegung
bewegungsmelder präsenzmelder rauchmelder wassermelder wassersensor leck erschütterung vibration
neigung schloss riegel öffnung offen geschlossen zu auf an aus ein
temperatur feuchte feuchtigkeit luftfeuchtigkeit luftdruck druck helligkeit beleuchtung lux
lautstärke geräusch schall lärm co2 voc feinstaub luftqualität rauch gas wasser strom spannung
leistung energie verbrauch erzeugung einspeisung batterie akku ladung ladezustand laden lädt
füllstand gewicht waage abstand entfernung distanz winkel geschwindigkeit position höhe ziel
anzahl personen person mensch tier hund katze haustier fahrzeug paket erkannt erkennung gesehen
körbchen korb napf futter futternapf wassernapf kratzbaum käfig decke hundebett katzenklo leine
status zustand modus betrieb aktiv inaktiv bereit pause läuft fertig fehler störung warnung alarm
signal verbindung verbunden erreichbar online offline wlan bluetooth zigbee funk netz netzwerk
zeit dauer timer wecker kalender termin plan zeitplan tag nacht morgen mittag abend dämmerung
tags nachts morgens mittags abends heute gestern früh spät werktag wochenende feiertag
sender empfänger reichweite ausser tracker halsband anhänger schlüssel gps standort ort nähe nah fern
sieht sehen hört hören zuhören meldet melden misst messen benutzt genutzt frei besetzt leer voll
ein eine einen der die das im am in an auf bei von mit ohne und oder nicht noch mehr weniger
nach draussen drinnen
sonne sonnenaufgang sonnenuntergang wetter regen wind schnee frost aussen aussentemperatur
innentemperatur vorlauf rücklauf sollwert istwert soll ist wert stufe szene gruppe alle gesamt
summe mittel durchschnitt letzte letzter wechsel raumwechsel übergang richtung eintritt austritt
schlaf schlafen wach aufstehen aufgestanden sitzen sitzt liegen liegt stehen steht kochen essen
arbeiten arbeit duschen baden fernsehen spielen lesen besuch gast gäste urlaub abwesend anwesend
zuhause daheim unterwegs weg heimweg ankunft
schläft isst kocht arbeitet duscht badet spielt liest schaut fern geht kommt bleibt jemand niemand
keiner wer wo welchem welcher ist sind war da hier dort haus wohnung bewohner ruhig ruhe still stille
dunkel hell leise laut müde einbruch gefahr sicher unsicher lange kurz gerade eben oft selten
room area zone left right top bottom front back inside outside main side upper lower
couch chair armchair desk table bed bedside wardrobe shelf door gate window stairs staircase hallway
corridor entrance entry exit shower tub
sink basement attic garage workshop garden terrace patio balcony yard driveway
stove oven hob hood fridge freezer dishwasher coffee kettle microwave washer dryer vacuum robot mower
light lamp bulb strip dimmer switch button plug outlet socket relay blind blinds shutter shade
curtain awning heating heater radiator thermostat valve fireplace boiler heatpump climate fan
ventilation purifier humidifier dehumidifier television screen display projector speaker amplifier
console computer laptop phone printer camera doorbell intercom satellite microphone charger car bike
detector meter counter contact presence occupancy occupied motion smoke leak moisture vibration tilt
lock opening open closed temperature humidity pressure illuminance brightness volume noise sound
air quality power energy voltage current consumption battery charge charging level weight scale
distance angle speed position height target count people person human animal pet dog cat vehicle
package detected detection seen basket bowl food state status mode active inactive ready idle
running done error problem warning alert connection connected reachable time duration schedule
day night morning noon evening dusk dawn sun sunrise sunset weather rain snow outdoor indoor
setpoint value scene group all total sum average last change transition direction enter leave
sleep sleeping awake sitting lying standing cooking eating working guest guests away home
"""


def norm(wort: str) -> str:
    """Klein, ohne Umlaute: so stehen Wörter in Kennungen („kuche“, „tur“)."""
    w = wort.lower()
    for von, nach in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ß", "ss")):
        w = w.replace(von, nach)
    return w


# normierte Form → Anzeigeform
WOERTER: dict[str, str] = {norm(w): w for w in _LISTE.split()}
_TEILE = re.compile(r"[^\W_]+")
_KURZE_ZAHL = re.compile(r"^\d{1,3}$")


def pruefe_woerter(woerter: Iterable[str]) -> list[str]:
    """Eigene erlaubte Wörter säubern: einzelne Wörter ohne Ziffern, klein, ohne Doppelte."""
    aus: list[str] = []
    for roh in woerter:
        for w in _TEILE.findall(str(roh)):
            w = w.lower()
            if len(w) >= 2 and not any(z.isdigit() for z in w) and w not in aus:
                aus.append(w)
    if len(aus) > MAX_EIGENE_WOERTER:
        raise ValueError(f"Höchstens {MAX_EIGENE_WOERTER} eigene Wörter")
    return aus


def ist_harmlos(wort: str, erlaubt: Iterable[str] = ()) -> bool:
    """Ein gewöhnliches Wort der Liste (oder vom Bewohner erlaubt), kein Name?"""
    n = norm(wort)
    return n in WOERTER or n in {norm(w) for w in erlaubt}


def _zerlege(wort: str, bekannt: dict[str, str], tiefe: int = 0) -> list[str] | None:
    """Zusammengesetztes Wort in bekannte Teile zerlegen („sofazone“ → Sofa, Zone)."""
    if wort in bekannt:
        return [bekannt[wort]]
    if tiefe >= 3:
        return None
    for i in range(len(wort) - 3, 2, -1):  # längster Anfang zuerst
        kopf, rest = wort[:i], wort[i:]
        if kopf not in bekannt:
            continue
        for r in (rest, rest[1:] if rest[0] in "sn" and len(rest) > 3 else ""):  # Fugen-s, Fugen-n
            if r and (teile := _zerlege(r, bekannt, tiefe + 1)) is not None:
                return [bekannt[kopf], *teile]
    return None


def bezeichnung(
    texte: Iterable[str], namen: dict[str, str], erlaubt: Iterable[str] = ()
) -> tuple[str, list[str]]:
    """Aus Name und Kennung einer Quelle die Wörter holen, die an die KI dürfen.

    `namen`: bekannte Räume und Personen → Schlüssel (r01, p01). Gibt zurück:
    (Bezeichnung für die KI, weggelassene Wörter). Die weggelassenen Wörter
    bleiben im Haus und zeigen dem Bewohner, was die KI nicht erfährt.
    """
    bekannt = dict(WOERTER)
    bekannt.update({norm(w): w.lower() for w in erlaubt})
    einzel: dict[str, str] = {}
    mehr: list[tuple[str, str]] = []
    for name, schluessel in namen.items():
        teile = [norm(t) for t in _TEILE.findall(name)]
        if not teile or len("".join(teile)) < 3:
            continue
        if len(teile) == 1:
            einzel[teile[0]] = schluessel
        else:
            mehr.append((" ".join(teile), schluessel))
    mehr.sort(key=lambda x: len(x[0]), reverse=True)
    bekannt.update(einzel)  # Räume und Personen gehen vor: nie als Wort, immer als Schlüssel
    schluessel_werte = set(namen.values())

    aus: list[str] = []
    weg: list[str] = []
    for text in texte:
        roh = _TEILE.findall(text or "")
        zeile = " ".join(norm(t) for t in roh)
        for name, schluessel in mehr:
            zeile = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", schluessel, zeile)
        for t in zeile.split():
            if t in schluessel_werte:
                wort: list[str] | None = [t]
            elif _KURZE_ZAHL.match(t) or len(t) == 1:  # „Raum A“, „Zone 2“
                wort = [t]
            elif any(z.isdigit() for z in t):
                wort = None  # Seriennummern, Geräte-Kennungen
            else:
                wort = _zerlege(t, bekannt)
                if wort is None and t.endswith("s") and t[:-1] in einzel:  # „Erikas“
                    wort = [einzel[t[:-1]]]
                if wort is None:  # „kueche“ statt „kuche“
                    wort = _zerlege(t.replace("ae", "a").replace("oe", "o").replace("ue", "u"), bekannt)
            if wort is None:
                if t not in weg:
                    weg.append(t)
                continue
            aus.extend(w for w in wort if w not in aus)
    return " ".join(aus[:MAX_WOERTER_JE_QUELLE]), weg
