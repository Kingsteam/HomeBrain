"""Konstanten von HomeBrain."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "homebrain"
NAME: Final = "HomeBrain"

STORE_KEY: Final = "homebrain.regelwerk"
STORE_VERSION: Final = 1

SIGNAL_FRAGE: Final = "homebrain_frage_{}"
SIGNAL_DIAGNOSE: Final = "homebrain_diagnose"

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
