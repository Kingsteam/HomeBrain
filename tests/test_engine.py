"""Rechenkern ohne Home Assistant."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.homebrain.engine import (
    Antwortzustand,
    Beitrag,
    rechne,
    wahrscheinlichkeit,
)
from custom_components.homebrain.regelwerk import Bedingung, Frage, Hinweis

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _h(name: str, punkte: float) -> Hinweis:
    return Hinweis(name, "f", name, "binary_sensor.x", Bedingung("zustand_ist", "on"), punkte)


@pytest.mark.parametrize(
    ("punkte", "prozent"),
    [(-3, 5), (-2, 12), (-1, 27), (0, 50), (1, 73), (2, 88), (3, 95), (5, 99)],
)
def test_umrechnung_wie_im_konzept(punkte, prozent):
    assert round(wahrscheinlichkeit(punkte) * 100) == prozent


def test_ofen_beispiel_fall_a_nein_88_prozent():
    """Konzept 6.8, Fall A: +0,5 -2 -1 +0,5 = -2 → Nein, Sicherheit 88 %."""
    frage = Frage("f", "Mensch im Essbereich")
    b = [Beitrag(_h(n, p), True, p) for n, p in [("ofen", 0.5), ("weg", -2), ("still", -1), ("daheim", 0.5)]]
    e = rechne(frage, b)
    z = Antwortzustand(antwort=False, seit=T0)
    assert z.ziel(frage, e) is False
    assert round(Antwortzustand.sicherheit(False, e) * 100) == 88


def test_hysterese_haelt_die_antwort():
    frage = Frage("f", "x", kippen_ja=60, kippen_nein=40)
    z = Antwortzustand(antwort=False, seit=T0)
    ja = rechne(frage, [Beitrag(_h("a", 1), True, 1)])  # 73 %
    assert z.aktualisiere(frage, ja, T0) is True and z.antwort is True
    mitte = rechne(frage, [Beitrag(_h("a", 0), True, 0)])  # 50 %: bleibt Ja
    assert z.aktualisiere(frage, mitte, T0) is False and z.antwort is True
    assert Antwortzustand.sicherheit(True, mitte) == 0.5
    nein = rechne(frage, [Beitrag(_h("a", -1), True, -1)])  # 27 %
    assert z.aktualisiere(frage, nein, T0) is True and z.antwort is False


def test_mindestdauer():
    frage = Frage("f", "x", mindestdauer_s=10)
    z = Antwortzustand(antwort=False, seit=T0)
    ja = rechne(frage, [Beitrag(_h("a", 3), True, 3)])
    assert z.aktualisiere(frage, ja, T0) is False
    assert z.faellig_in(frage, T0 + timedelta(seconds=4)) == pytest.approx(6)
    assert z.aktualisiere(frage, ja, T0 + timedelta(seconds=10)) is True


def test_fehlende_daten_heissen_vorgabe_nie_nein_aus_versehen():
    frage = Frage("f", "x", vorgabe_ohne_daten=True, mindest_hinweise=1)
    e = rechne(frage, [Beitrag(_h("a", -5), None, 0)])
    assert e.daten_ok is False
    z = Antwortzustand(antwort=False, seit=T0)
    assert z.ziel(frage, e) is True
    assert Antwortzustand.sicherheit(True, e) == 0.5
    assert "nicht verfügbar" in e.grund(frage, True)
