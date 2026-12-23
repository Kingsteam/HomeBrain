"""Konstanten von HomeBrain."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "homebrain"
NAME: Final = "HomeBrain"

STORE_KEY: Final = "homebrain.regelwerk"
STORE_VERSION: Final = 1

SIGNAL_FRAGE: Final = "homebrain_frage_{}"

# Grenzen des Regelwerks (siehe docs/KONZEPT.md, Abschnitt Obergrenzen)
MAX_FRAGEN: Final = 60
MAX_HINWEISE: Final = 600
# Voraussetzungen je Kante („nur wenn“)
MAX_NUR_WENN: Final = 3
PUNKTE_MIN: Final = -10.0
PUNKTE_MAX: Final = 10.0
MINDESTDAUER_MAX_S: Final = 3600
SEIT_MINDESTENS_MAX_S: Final = 86400

# Zustände, die als „weiß nicht“ zählen (nie als „nein“)
UNBEKANNT: Final = frozenset({"unavailable", "unknown", "none", ""})

BEDINGUNGEN: Final = ("zustand_ist", "zustand_nicht", "zahl_ueber", "zahl_unter")

# Ortsfragen („In welchem Raum ist …?“, ab 0.2)
MAX_RAEUME: Final = 40
MAX_ORTSFRAGEN: Final = 10
ORT_ARTEN: Final = ("person", "tier")
ORT_WEG: Final = "weg"
ORT_UNBEKANNT: Final = "unbekannt"
ATTR_PERSONEN: Final = "personen"  # optionales Attribut der Belegt-Quelle: wie viele im Raum
# Vorgaben der Grundgewichte je Ortsfrage (ab 0.4 im Regelwerk unter „gewichte“
# einstellbar; hier stehen nur die Werte, die gelten, wenn das Regelwerk nichts sagt).
ORT_GEWICHTE: Final[dict[str, float]] = {
    "belegt": 2.0,  # Raum belegt
    "frei": -1.0,  # Raum sicher frei (schwach: Schlafende sieht das Radar oft nicht)
    "gedaechtnis": 2.5,  # zuletzt hier gesehen (nimmt mit der Halbwertszeit ab)
    "meldung": 5.0,  # jemand hat den Raum bestätigt (nimmt ebenso ab)
    "raumwechsel": 3.0,  # Raumwechsel gemeldet: das Gedächtnis zieht mit
    "nachbar": 0.5,  # Nachbarraum des letzten Raums
    "ausschluss": -3.0,  # dort ist schon jemand anderes, allein
    "ausschluss_ab": 0.7,  # ab dieser Sicherheit zählt der Ausschluss
    "weg_grundwert": -2.0,  # Punkte für „weg“, bevor ein gewogener Weg-Hinweis zählt
    "min_wahrscheinlichkeit": 0.4,  # darunter: unbekannt
    "wechsel_abstand": 0.15,  # so viel muss ein neuer Raum vorne liegen
    "ueberzaehlig": 0.0,  # Bilanz: im Raum ist eine Figur mehr als bekannte Bewohner (0 = aus)
}
# Erlaubte Bereiche der Gewichte (Prüfung beim Speichern)
ORT_GEWICHTE_GRENZEN: Final[dict[str, tuple[float, float]]] = {
    "belegt": (-10.0, 10.0),
    "frei": (-10.0, 10.0),
    "gedaechtnis": (0.0, 10.0),
    "meldung": (0.0, 10.0),
    "raumwechsel": (0.0, 10.0),
    "nachbar": (-10.0, 10.0),
    "ausschluss": (-10.0, 0.0),
    "ausschluss_ab": (0.5, 1.0),
    "weg_grundwert": (-10.0, 10.0),
    "min_wahrscheinlichkeit": (0.0, 0.95),
    "wechsel_abstand": (0.0, 0.5),
    "ueberzaehlig": (0.0, 10.0),
}
ORT_WEG_HART_SICHERHEIT: Final = 0.9  # Sicherheit, wenn eine harte Weg-Bedingung zutrifft
ORT_TAKT_S: Final = 60  # Nachrechnen, weil das Gedächtnis mit der Zeit nachlässt
MAX_RUECKMELDUNGEN: Final = 500
STORE_KEY_RUECKMELDUNGEN: Final = "homebrain.rueckmeldungen"
ATTR_VON: Final = "von_id"  # Attribute einer Raumwechsel-Quelle (Ereignis-Entität)
ATTR_NACH: Final = "nach_id"

# Schlussnetz (ab 0.5): Merkmale und Verweise auf andere Knoten
MAX_MERKMALE: Final = 200
MERKMAL_ARTEN: Final = ("bedingung", "mindestens", "zaehler", "folge", "uhrzeit")
NACHWIRKUNG_MAX_S: Final = 7 * 86400  # so lange darf ein Merkmal nachwirken
MAX_ZAEHLER: Final = 200  # höchstens so viele Ereignisse merkt sich ein Zähler
# Statt einer Entität darf eine Quelle auf einen anderen Knoten zeigen:
# „merkmal.<id>“ (Ja/Nein) oder „schluss.<frage oder ortsfrage>“ (Wahrscheinlichkeit).
VERWEIS_MERKMAL: Final = "merkmal"
VERWEIS_SCHLUSS: Final = "schluss"

# Zustandsknoten, sichere Momente, Gewohnheiten (ab 0.6)
MAX_ZUSTAENDE: Final = 10
MAX_WERTE: Final = 16  # Werte je Zustandsknoten
GLEICHSTAND_ABSTAND: Final = 0.1  # so weit muss ein Wert über dem Gleichstand liegen
MAX_LOSLASSEN: Final = 10  # Auslöser zum Loslassen je Zustandsknoten
VERFALL_MAX_S: Final = 7 * 86400  # so langsam darf eine Erinnerung höchstens verblassen
MAX_URSACHEN: Final = 2  # verborgene Ursachen je Zustandsknoten (Rechenaufwand verdoppelt sich je Ursache)
MAX_ANKER: Final = 100
MAX_GEWOHNHEITEN: Final = 100
TAGTYPEN: Final = ("alle", "werktag", "wochenende")
STORE_KEY_PRUEFPUNKTE: Final = "homebrain.pruefpunkte"
MAX_PRUEFPUNKTE: Final = 2000

# Stand des Netzes über einen Neustart behalten (ab 0.12)
STORE_KEY_STAND: Final = "homebrain.stand"
STAND_FORMAT: Final = 1
STAND_TAKT_S: Final = 300  # so oft wird im Betrieb gesichert (dazu beim Beenden)
STAND_MAX_S: Final = 7 * 86400  # älter: verwerfen
AUSZEIT_KURZ_S: Final = 3600  # bis hierher gelten auch die angezeigten Antworten weiter
# Nach dem Start: so lange wartet eine Antwort höchstens auf Quellen, die noch nicht da sind
HALTEN_MAX_S: Final = 600  # während Home Assistant noch hochfährt
HALTEN_NACH_START_S: Final = 30  # ab „Home Assistant ist gestartet“

# Verlauf der Änderungen am Regelwerk (ab 0.3)
STORE_KEY_VERLAUF: Final = "homebrain.verlauf"
MAX_VERLAUF: Final = 100

# KI-Dienste, Auffälligkeiten und Nachfragen (ab 0.8)
STORE_KEY_KI_DIENSTE: Final = "homebrain.ki_dienste"
STORE_KEY_EINSTELLUNGEN: Final = "homebrain.einstellungen"
KI_DIENST_ARTEN: Final = ("anthropic", "openai")
MAX_KI_DIENSTE: Final = 10
EREIGNIS_NACHFRAGE: Final = "homebrain_nachfrage"
EREIGNIS_AUFFAELLIG: Final = "homebrain_auffaellig"
AKTION_VORSILBE: Final = "HOMEBRAIN"
