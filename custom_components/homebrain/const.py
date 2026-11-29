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
ORT_BELEGT_PUNKTE: Final = 2.0  # Raum belegt
ORT_FREI_PUNKTE: Final = -1.0  # Raum sicher frei (schwach: Schlafende sieht das Radar oft nicht)
ORT_GEDAECHTNIS_PUNKTE: Final = 2.5  # zuletzt hier gesehen (nimmt mit der Halbwertszeit ab)
ORT_MELDUNG_PUNKTE: Final = 5.0  # jemand hat den Raum bestätigt (nimmt ebenso ab)
ORT_NACHBAR_PUNKTE: Final = 0.5  # Nachbarraum des letzten Raums
ORT_AUSSCHLUSS_PUNKTE: Final = -3.0  # dort ist schon jemand anderes, allein
ORT_AUSSCHLUSS_AB: Final = 0.7  # ab dieser Sicherheit zählt der Ausschluss
ORT_MIN_WAHRSCHEINLICHKEIT: Final = 0.4  # darunter: unbekannt
ORT_WECHSEL_ABSTAND: Final = 0.15  # so viel muss ein neuer Raum vorne liegen
ORT_TAKT_S: Final = 60  # Nachrechnen, weil das Gedächtnis mit der Zeit nachlässt
MAX_RUECKMELDUNGEN: Final = 500
STORE_KEY_RUECKMELDUNGEN: Final = "homebrain.rueckmeldungen"
ORT_WECHSEL_PUNKTE: Final = 3.0  # Raumwechsel gemeldet: das Gedächtnis zieht mit
ATTR_VON: Final = "von_id"  # Attribute einer Raumwechsel-Quelle (Ereignis-Entität)
ATTR_NACH: Final = "nach_id"

# Verlauf der Änderungen am Regelwerk (ab 0.3)
STORE_KEY_VERLAUF: Final = "homebrain.verlauf"
MAX_VERLAUF: Final = 100
