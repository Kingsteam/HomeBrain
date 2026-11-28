"""Ortsfragen: reine Rechnung (ohne Home Assistant)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.homebrain.const import ORT_UNBEKANNT, ORT_WEG
from custom_components.homebrain.ort import Gedaechtnis, OrtBeitrag, OrtZustand, RaumLage, rechne_ort
from custom_components.homebrain.regelwerk import Regelwerk

T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
HWZ = 1800


def lage(**belegt: bool | None) -> list[RaumLage]:
    return [RaumLage(r, r.upper(), b) for r, b in belegt.items()]


def test_belegter_raum_gewinnt():
    e = rechne_ort(lage(a=True, b=False, c=False), {}, Gedaechtnis(), T0, HWZ)
    assert e.ziel == "a"
    assert e.sicherheit("a") > 0.5
    assert "A belegt" in e.grund("a", {"a": "A"})


def test_nichts_belegt_ohne_gedaechtnis_ist_unbekannt():
    e = rechne_ort(lage(a=False, b=False), {}, Gedaechtnis(), T0, HWZ)
    assert e.ziel == ORT_UNBEKANNT


def test_keine_daten_ist_unbekannt_nie_ein_raum():
    e = rechne_ort(lage(a=None, b=None), {}, Gedaechtnis(), T0, HWZ)
    assert e.ziel == ORT_UNBEKANNT
    assert not e.daten_ok


def test_gedaechtnis_haelt_den_raum_wenn_radar_nichts_sieht():
    g = Gedaechtnis()
    g.merke("b", T0)
    e = rechne_ort(lage(a=False, b=False), {}, g, T0 + timedelta(minutes=5), HWZ)
    assert e.ziel == "b"
    # nach Stunden ohne Bestätigung verblasst es
    spaet = rechne_ort(lage(a=False, b=False), {}, g, T0 + timedelta(hours=3), HWZ)
    assert spaet.ziel == ORT_UNBEKANNT


def test_wechsel_wenn_neuer_raum_belegt_und_alter_frei():
    g = Gedaechtnis()
    g.merke("a", T0)
    e = rechne_ort(lage(a=False, b=True), {}, g, T0 + timedelta(seconds=30), HWZ)
    assert e.ziel == "b"


def test_hinweis_entscheidet_zwischen_zwei_belegten_raeumen():
    hinweise = {"b": [OrtBeitrag("Kamera sieht Person", 3)]}
    e = rechne_ort(lage(a=True, b=True), hinweise, Gedaechtnis(), T0, HWZ)
    assert e.ziel == "b"


def test_ausschluss_schiebt_das_tier_in_den_anderen_raum():
    # Person sicher in a, a ist mit einer Person belegt → Tier ist in b
    raeume = [RaumLage("a", "A", True, personen=1), RaumLage("b", "B", True, personen=1)]
    e = rechne_ort(raeume, {}, Gedaechtnis(), T0, HWZ, besetzt_von_anderen={"a": 0.9})
    assert e.ziel == "b"


def test_kein_ausschluss_wenn_zwei_im_raum():
    raeume = [RaumLage("a", "A", True, personen=2), RaumLage("b", "B", False, personen=0)]
    e = rechne_ort(raeume, {}, Gedaechtnis(), T0, HWZ, besetzt_von_anderen={"a": 0.9})
    assert e.ziel == "a"


def test_weg():
    e = rechne_ort(lage(a=True), {}, Gedaechtnis(), T0, HWZ, weg_grund="Telefon weg")
    assert e.ziel == ORT_WEG
    assert e.grund(ORT_WEG, {}) == "Telefon weg"


def test_bestaetigung_wiegt_mehr_als_belegt_anderswo():
    g = Gedaechtnis()
    g.bestaetigt("a", T0)
    e = rechne_ort(lage(a=False, b=True), {}, g, T0 + timedelta(minutes=1), HWZ)
    assert e.ziel == "a"


def test_hysterese_und_mindestdauer():
    z = OrtZustand("a", T0)
    knapp = rechne_ort(lage(a=True, b=True), {"b": [OrtBeitrag("x", 0.2)]}, Gedaechtnis(), T0, HWZ)
    assert knapp.ziel == "b"
    assert not z.aktualisiere(knapp, T0, 0)  # liegt nicht deutlich genug vorne
    assert z.antwort == "a"
    klar = rechne_ort(lage(a=False, b=True), {}, Gedaechtnis(), T0, HWZ)
    assert not z.aktualisiere(klar, T0, 5)  # Mindestdauer läuft
    assert z.faellig_in(T0, 5) == 5
    assert z.aktualisiere(klar, T0 + timedelta(seconds=5), 5)
    assert z.antwort == "b"


def _regelwerk(**aenderung) -> Regelwerk:
    daten = {
        "raeume": [
            {"id": "raum_a", "name": "A", "belegt": "binary_sensor.a", "nachbarn": ["raum_b"]},
            {"id": "raum_b", "name": "B", "belegt": "binary_sensor.b"},
        ],
        "ortsfragen": [
            {"id": "person_raum", "name": "Raum Person", "art": "person"},
            {"id": "tier_raum", "name": "Raum Tier", "art": "tier", "ausschluss": ["person_raum"]},
        ],
        "orthinweise": [
            {
                "id": "kamera_tier_b",
                "ortsfrage": "tier_raum",
                "raum": "raum_b",
                "quelle": "binary_sensor.kamera_b_tier",
                "bedingung": {"art": "zustand_ist", "wert": "on"},
                "punkte": 3,
            }
        ],
    }
    daten.update(aenderung)
    return Regelwerk.from_dict(daten)


def test_regelwerk_mit_orten_ist_gueltig():
    rw = _regelwerk()
    assert rw.validate() == []
    assert rw.quellen() == {"binary_sensor.a", "binary_sensor.b", "binary_sensor.kamera_b_tier"}
    assert Regelwerk.from_dict(rw.to_dict()).to_dict() == rw.to_dict()


def test_regelwerk_orte_fehler():
    rw = _regelwerk(
        raeume=[{"id": "weg", "belegt": "kein entity", "nachbarn": ["x"]}],
        ortsfragen=[{"id": "t", "art": "fisch", "ausschluss": ["spaeter"]}, {"id": "spaeter"}],
    )
    text = " ".join(rw.validate())
    for teil in (
        "nicht weg/unbekannt",
        "keine Entität",
        "Nachbar",
        "person oder tier",
        "frühere Ortsfrage",
        "Raum",
    ):
        assert teil in text
