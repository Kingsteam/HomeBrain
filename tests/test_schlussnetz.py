"""0.6: Muster, Tageszeit, veraltete Quellen, Fehlerkosten, Gewohnheiten, Bilanz,
sichere Momente, Zustandsknoten, Nachrechner.

Alle Geräte simuliert, keine Hausdaten. Die meisten Tests laufen ohne Home
Assistant direkt gegen den Rechenkern.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.homebrain import websocket as ws
from custom_components.homebrain.nachrechner import (
    Meldung,
    _Stand,
    kennzahlen,
    lerne_gewohnheiten,
    spiele,
    vergleiche,
)
from custom_components.homebrain.netz import MerkmalStand
from custom_components.homebrain.rechner import Netz, richtung, weich
from custom_components.homebrain.regelwerk import Bedingt, Bedingung, Frage, Merkmal, Regelwerk

from .conftest import beispiel_regelwerk
from .test_ort_ha import regelwerk_mit_orten

T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)  # ein Montag
AN = {"art": "zustand_ist", "wert": "on"}


def s(sekunden: float) -> datetime:
    return T0 + timedelta(seconds=sekunden)


class Welt(dict):
    """Simulierte Zustände, wie der Rechenkern sie liest."""

    def setze(self, entity_id: str, zustand: str, jetzt: datetime, **attribute: Any) -> None:
        alt = self.get(entity_id)
        seit = alt.last_changed if alt is not None and alt.state == zustand else jetzt
        self[entity_id] = _Stand(zustand, attribute, seit, jetzt, jetzt)


def baue(daten: dict[str, Any], welt: Welt, jetzt: datetime = T0) -> Netz:
    rw = Regelwerk.from_dict(daten)
    assert rw.validate() == []
    netz = Netz(rw, welt.get)
    netz.starte(jetzt)
    return netz


def _teil(quelle: str) -> Bedingt:
    return Bedingt(quelle, quelle, Bedingung("zustand_ist", "on"))


# --- Muster (Folge) -------------------------------------------------------------


def _folge(**mehr: Any) -> MerkmalStand:
    teile = [_teil("binary_sensor.tuer"), _teil("binary_sensor.flur"), _teil("binary_sensor.zimmer")]
    return MerkmalStand(Merkmal("heimkommen", "Heimkommen", art="folge", teile=teile, innerhalb_s=60, **mehr))


def test_folge_erkennt_die_reihenfolge():
    m = _folge(nachwirkung_s=120)
    m.rechne([False, False, False], s(0))
    m.rechne([True, False, False], s(1))
    m.rechne([False, True, False], s(10))
    assert m.wert is False and m.grund == "Schritt 2 von 3"
    m.rechne([False, False, True], s(20))
    assert m.wert is True
    m.rechne([False, False, False], s(100))
    assert m.wert is True  # wirkt nach
    m.rechne([False, False, False], s(141))
    assert m.wert is False


def test_folge_falsche_reihenfolge_und_zu_langsam():
    m = _folge()
    m.rechne([False, False, False], s(0))
    m.rechne([False, False, True], s(1))  # Zimmer zuerst: kein Muster
    m.rechne([False, True, False], s(5))
    m.rechne([True, False, False], s(10))
    assert m.wert is False and m.stufe == 1
    m.rechne([False, True, False], s(100))  # zu spät: von vorn
    assert m.stufe == 0 and m.wert is False


def test_folge_abbruch_und_streng():
    m = _folge(ohne=[_teil("binary_sensor.alarm")])
    m.rechne([False, False, False], s(0), ohne=[False])
    m.rechne([True, False, False], s(1), ohne=[False])
    m.rechne([False, True, False], s(5), ohne=[True])  # Abbruch-Bedingung trifft zu
    assert m.stufe == 0
    streng = _folge(streng=True)
    streng.rechne([False, True, False], s(0))  # Flur ist schon belegt
    streng.rechne([True, True, False], s(1))
    assert streng.stufe == 1  # zählt nicht: Flur wurde nicht neu wahr
    streng.rechne([True, False, False], s(2))
    streng.rechne([True, True, False], s(3))
    assert streng.stufe == 2


def test_folge_loest_nicht_dauernd_neu_aus():
    m = MerkmalStand(
        Merkmal("kurz", "Kurz", art="folge", teile=[_teil("a.a"), _teil("b.b")], nachwirkung_s=10)
    )
    m.rechne([False, False], s(0))
    m.rechne([True, True], s(1))
    assert m.wert is True
    m.rechne([True, True], s(20))
    assert m.wert is False  # Schritt 1 muss erst wieder enden


# --- Tageszeit ------------------------------------------------------------------


def test_uhrzeit_ueber_mitternacht_und_wochentag():
    m = MerkmalStand(Merkmal("nacht", "Nacht", art="uhrzeit", von="22:00", bis="06:00", tage=[0]))
    montag_23 = datetime(2026, 1, 5, 23, 0, tzinfo=UTC)
    assert m.rechne([], montag_23, lokal=montag_23) == 7 * 3600 + 1 and m.wert is True
    dienstag_5 = datetime(2026, 1, 6, 5, 0, tzinfo=UTC)
    m.rechne([], dienstag_5, lokal=dienstag_5)
    assert m.wert is True  # gehört noch zur Montagnacht
    dienstag_23 = datetime(2026, 1, 6, 23, 0, tzinfo=UTC)
    m.rechne([], dienstag_23, lokal=dienstag_23)
    assert m.wert is False  # Dienstag ist nicht gewählt
    mittag = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
    m.rechne([], mittag, lokal=mittag)
    assert m.wert is False


def test_uhrzeit_als_quelle_einer_frage():
    rw = beispiel_regelwerk()
    rw["merkmale"] = [{"id": "nacht", "name": "Nacht", "art": "uhrzeit", "von": "22:00", "bis": "06:00"}]
    rw["hinweise"].append(
        {
            "id": "nachts",
            "frage": "mensch_raum_a",
            "name": "Nacht",
            "quelle": "merkmal.nacht",
            "punkte": 3,
            "punkte_nein": -3,
        }
    )
    welt = Welt()
    netz = baue(rw, welt, datetime(2026, 1, 5, 23, 0, tzinfo=UTC))
    assert netz.stand["mensch_raum_a"].antwort is True
    netz.rechne_alles(datetime(2026, 1, 6, 12, 0, tzinfo=UTC))
    assert netz.stand["mensch_raum_a"].antwort is False


# --- veraltete Quellen ----------------------------------------------------------


def test_veraltete_quelle_zaehlt_als_weiss_nicht():
    rw = beispiel_regelwerk()
    rw["hinweise"][0]["bedingung"]["veraltet_nach_s"] = 600
    welt = Welt()
    welt.setze("binary_sensor.radar_a", "on", s(0))
    netz = baue(rw, welt, s(0))
    assert netz.stand["mensch_raum_a"].antwort is True
    frist = netz.rechne_alles(s(300))
    assert frist is not None and frist <= 301
    netz.rechne_alles(s(601))
    stand = netz.stand["mensch_raum_a"]
    assert stand.ergebnis.daten_ok is False  # keine frische Quelle mehr
    welt.setze("binary_sensor.radar_a", "on", s(700))  # meldet sich wieder
    netz.rechne_alles(s(700))
    assert netz.stand["mensch_raum_a"].ergebnis.daten_ok is True


# --- Fehlerkosten ---------------------------------------------------------------


def test_fehlerkosten_verschieben_die_grenzen():
    assert (Frage("a", "A").grenze_ja, Frage("a", "A").grenze_nein) == (60, 40)
    teuer_ja = Frage("a", "A", kosten_falsch_ja=9, kosten_falsch_nein=1)  # falsches Ja ist schlimm
    assert teuer_ja.grenze_ja == 95 and teuer_ja.grenze_nein == 85
    teuer_nein = Frage("a", "A", kosten_falsch_ja=1, kosten_falsch_nein=9)
    assert teuer_nein.grenze_ja == 15 and teuer_nein.grenze_nein == 5


def test_fehlerkosten_wirken_auf_die_antwort():
    rw = beispiel_regelwerk()
    rw["hinweise"][0]["punkte"] = 1.5  # 82 %
    welt = Welt()
    welt.setze("binary_sensor.radar_a", "on", T0)
    assert baue(rw, welt).stand["mensch_raum_a"].antwort is True
    rw["fragen"][0] |= {"kosten_falsch_ja": 9, "kosten_falsch_nein": 1}
    assert baue(rw, welt).stand["mensch_raum_a"].antwort is False  # 82 % reichen jetzt nicht


# --- Gewohnheiten ---------------------------------------------------------------


def test_gewohnheit_ist_eine_kante_aber_kein_messwert():
    rw = beispiel_regelwerk()
    stunden = [0.5] * 24
    stunden[12] = 0.9
    rw["gewohnheiten"] = [{"id": "mittags_da", "knoten": "mensch_raum_a", "stunden": stunden, "gewicht": 2}]
    welt = Welt()
    netz = baue(rw, welt)
    stand = netz.stand["mensch_raum_a"]
    assert stand.ergebnis.punkte == 2 * 0.8  # 90 % → 0,8 deutlich × Gewicht 2
    assert stand.ergebnis.daten_ok is False  # ohne Sensor bleibt es „keine Daten“
    welt.setze("binary_sensor.radar_a", "off", T0)
    netz.rechne_alles(s(1))
    assert netz.stand["mensch_raum_a"].ergebnis.daten_ok is True
    netz.rechne_alles(s(3600))  # 13 Uhr: 50 % → kein Beitrag
    assert netz.stand["mensch_raum_a"].ergebnis.punkte == 0


def test_gewohnheit_nur_am_passenden_tag():
    rw = beispiel_regelwerk()
    rw["gewohnheiten"] = [
        {"id": "we", "knoten": "mensch_raum_a", "tagtyp": "wochenende", "stunden": [0.9] * 24, "gewicht": 2}
    ]
    netz = baue(rw, Welt())  # Montag
    assert netz.stand["mensch_raum_a"].ergebnis.punkte == 0
    netz.rechne_alles(T0 + timedelta(days=5))  # Samstag
    assert netz.stand["mensch_raum_a"].ergebnis.punkte > 1


# --- Bilanz ---------------------------------------------------------------------


def _orte(welt: Welt, a: int, b: int, kamera: str = "on") -> None:
    welt.setze("binary_sensor.belegt_a", "on" if a else "off", T0, personen=a)
    welt.setze("binary_sensor.belegt_b", "on" if b else "off", T0, personen=b)
    welt.setze("binary_sensor.kamera_a_person", kamera, T0)
    welt.setze("device_tracker.telefon", "home", T0)
    welt.setze("input_boolean.besuch", "off", T0)


def test_bilanz_eine_figur_mehr_als_bekannte_bewohner():
    rw = regelwerk_mit_orten()
    welt = Welt()
    _orte(welt, a=2, b=0)
    netz = baue(rw, welt)
    ohne = netz.orte["tier_raum"].ergebnis.wahrscheinlichkeiten["raum_a"]
    rw["ortsfragen"][1]["gewichte"] = {"ueberzaehlig": 3}
    netz = baue(rw, welt)
    stand = netz.orte["tier_raum"]
    assert stand.antwort == "raum_a"
    assert stand.ergebnis.wahrscheinlichkeiten["raum_a"] > ohne
    assert "Figur" in stand.attribute()["grund"]


def test_bilanz_person_allein_bleibt_ausschluss():
    rw = regelwerk_mit_orten()
    rw["ortsfragen"][1]["gewichte"] = {"ueberzaehlig": 3}
    welt = Welt()
    _orte(welt, a=1, b=1)
    netz = baue(rw, welt)
    assert netz.orte["person_raum"].antwort == "raum_a"
    assert netz.orte["tier_raum"].antwort == "raum_b"


# --- Zustandsknoten -------------------------------------------------------------


def zustand_regelwerk() -> dict[str, Any]:
    """Ein Tier mit Funk-Sender: innen, im Flur oder weg. Nach „weg“ geht es nur durch die Tür."""
    return {
        "merkmale": [
            {
                "id": "tuer_kuerzlich",
                "name": "Tür kürzlich offen",
                "quelle": "binary_sensor.tuer",
                "nachwirkung_s": 120,
            }
        ],
        "zustaende": [
            {
                "id": "tier_wo",
                "name": "Wo ist das Tier",
                "werte": ["innen", "flur", "weg"],
                "verweildauer_s": 300,
                "wege": {"innen": ["flur"], "flur": ["innen", "weg"], "weg": ["flur"]},
                "tore": [
                    {"von": "flur", "nach": "weg", "quelle": "merkmal.tuer_kuerzlich", "faktor_offen": 3},
                    {"von": "weg", "nach": "flur", "quelle": "merkmal.tuer_kuerzlich"},
                ],
                "ursachen": [{"id": "sender_am_tier", "name": "Sender am Tier", "wechsel_pro_stunde": 0.1}],
                "beobachtungen": [
                    {
                        "id": "sender_fern",
                        "name": "Sender außer Reichweite",
                        "quelle": "binary_sensor.sender_fern",
                        "wert": "weg",
                        "trifft": 0.95,
                        "sonst": 0.05,
                        "ursache": "sender_am_tier",
                    },
                    {
                        "id": "radar_innen",
                        "name": "Radar sieht eine Figur mehr",
                        "quelle": "binary_sensor.figur_innen",
                        "wert": "innen",
                        "trifft": 0.8,
                        "sonst": 0.05,
                    },
                    {
                        "id": "kamera_flur",
                        "name": "Kamera Flur sieht ein Tier",
                        "quelle": "binary_sensor.kamera_flur_tier",
                        "wert": "flur",
                        "trifft": 0.7,
                        "sonst": 0.02,
                    },
                ],
                "mindestdauer_s": 0,
            }
        ],
    }


def _lauf(netz: Netz, welt: Welt, von: float, bis: float, schritt: float = 30) -> None:
    t = von
    while t <= bis:
        netz.rechne_alles(s(t))
        t += schritt


def _tierwelt(tuer="off", fern="off", figur="on", flur="off") -> Welt:
    welt = Welt()
    welt.setze("binary_sensor.tuer", tuer, T0)
    welt.setze("binary_sensor.sender_fern", fern, T0)
    welt.setze("binary_sensor.figur_innen", figur, T0)
    welt.setze("binary_sensor.kamera_flur_tier", flur, T0)
    return welt


def test_zustand_tuer_zu_sender_fern_heisst_sender_ab():
    """Der Sender meldet „fern“, die Tür war aber nie offen: Das Tier ist da, der Sender ist ab."""
    welt = _tierwelt()
    netz = baue(zustand_regelwerk(), welt)
    _lauf(netz, welt, 30, 300)
    stand = netz.zustaende["tier_wo"]
    assert stand.antwort == "innen"
    welt.setze("binary_sensor.sender_fern", "on", s(330))
    _lauf(netz, welt, 330, 1800)
    assert stand.antwort == "innen"  # ohne offene Tür führt kein Weg nach „weg“
    assert stand.filter.anteile()["weg"] < 0.02
    assert stand.filter.ursache("sender_am_tier") < 0.2  # das Netz erklärt es selbst
    assert stand.attribute()["ursachen"]["sender_am_tier"] <= 20


def test_zustand_durch_die_tuer_ist_das_tier_weg():
    welt = _tierwelt()
    netz = baue(zustand_regelwerk(), welt)
    _lauf(netz, welt, 30, 300)
    welt.setze("binary_sensor.figur_innen", "off", s(330))
    welt.setze("binary_sensor.kamera_flur_tier", "on", s(330))
    _lauf(netz, welt, 330, 360)
    assert netz.zustaende["tier_wo"].antwort == "flur"
    welt.setze("binary_sensor.tuer", "on", s(390))
    welt.setze("binary_sensor.kamera_flur_tier", "off", s(390))
    netz.rechne_alles(s(390))
    welt.setze("binary_sensor.tuer", "off", s(420))
    welt.setze("binary_sensor.sender_fern", "on", s(420))
    _lauf(netz, welt, 420, 900)
    stand = netz.zustaende["tier_wo"]
    assert stand.antwort == "weg"
    assert stand.filter.ursache("sender_am_tier") > 0.8
    # Solange die Tür zu bleibt, kommt es nicht unbemerkt zurück
    _lauf(netz, welt, 930, 3600)
    assert stand.antwort == "weg"


def test_zustand_anhaltende_beobachtung_ist_kein_neuer_beweis():
    """Dieselbe Meldung zehnmal in einer Minute zählt nicht zehnfach."""
    rw = zustand_regelwerk()
    welt_a, welt_b = _tierwelt(figur="off", flur="on"), _tierwelt(figur="off", flur="on")
    oft, selten = baue(rw, welt_a), baue(rw, welt_b)
    for i in range(1, 61):
        oft.rechne_alles(s(i))
    selten.rechne_alles(s(60))
    a, b = oft.zustaende["tier_wo"].filter.anteile(), selten.zustaende["tier_wo"].filter.anteile()
    assert abs(a["flur"] - b["flur"]) < 0.05


def test_zustand_als_quelle_und_ursache_als_quelle():
    rw = zustand_regelwerk() | {
        "fragen": [{"id": "tier_fort", "name": "Tier fort"}, {"id": "sender_ab", "name": "Sender ab"}],
        "hinweise": [
            {
                "id": "aus_zustand",
                "frage": "tier_fort",
                "quelle": "schluss.tier_wo",
                "bedingung": {"art": "zustand_ist", "wert": "weg"},
                "punkte": 4,
                "punkte_nein": -4,
            },
            {
                "id": "aus_ursache",
                "frage": "sender_ab",
                "quelle": "schluss.tier_wo",
                "bedingung": {"art": "zustand_nicht", "wert": "on", "attribut": "sender_am_tier"},
                "punkte": 4,
                "punkte_nein": -4,
            },
        ],
    }
    welt = _tierwelt(fern="on")
    netz = baue(rw, welt)
    _lauf(netz, welt, 30, 1800)
    assert netz.stand["tier_fort"].antwort is False
    assert netz.stand["sender_ab"].antwort is True
    assert netz.antwort("tier_wo")["antwort"] == "innen"
    assert "tier_wo" in netz.sichtbare()


def test_zustand_gewohnheit_zieht_mit():
    rw = zustand_regelwerk()
    welt = _tierwelt(figur="unknown")
    ohne = baue(rw, welt)
    _lauf(ohne, welt, 60, 1200, 60)
    rw["gewohnheiten"] = [{"id": "mittags_flur", "knoten": "tier_wo", "wert": "flur", "stunden": [0.9] * 24}]
    mit = baue(rw, welt)
    _lauf(mit, welt, 60, 1200, 60)
    assert (
        mit.zustaende["tier_wo"].filter.anteile()["flur"] > ohne.zustaende["tier_wo"].filter.anteile()["flur"]
    )


def test_zustand_validierung():
    rw = zustand_regelwerk()
    rw["zustaende"][0]["wege"]["innen"] = ["garten"]
    rw["zustaende"][0]["beobachtungen"][0]["ursache"] = "gibt_es_nicht"
    fehler = " ".join(Regelwerk.from_dict(rw).validate())
    assert "unbekannte Werte" in fehler and "gibt_es_nicht" in fehler


# --- sichere Momente (Anker) ----------------------------------------------------


def anker_regelwerk() -> dict[str, Any]:
    rw = zustand_regelwerk()
    rw["anker"] = [
        {
            "id": "napf",
            "name": "Futternapf benutzt",
            "quelle": "binary_sensor.napf",
            "knoten": "tier_wo",
            "wert": "innen",
        }
    ]
    return rw


def test_anker_schreibt_pruefpunkt_und_wirkt():
    welt = _tierwelt(figur="off", flur="on")
    welt.setze("binary_sensor.napf", "off", T0)
    netz = baue(anker_regelwerk(), welt)
    _lauf(netz, welt, 30, 300)
    assert netz.zustaende["tier_wo"].antwort == "flur"
    welt.setze("binary_sensor.napf", "on", s(330))
    welt.setze("binary_sensor.kamera_flur_tier", "off", s(330))
    netz.rechne_alles(s(330))
    assert len(netz.pruefpunkte) == 1
    p = netz.pruefpunkte[0]
    assert p["vermutung"] == "flur" and p["richtig"] == "innen" and p["treffer"] is False
    assert p["quelle"] == "anker:napf" and "kamera_flur" in p["kanten"]  # Lerndaten: Kanten-Werte
    assert netz.zustaende["tier_wo"].antwort == "innen"  # die Wahrheit wirkt sofort
    netz.rechne_alles(s(360))
    assert len(netz.pruefpunkte) == 1  # nur beim Eintreten, nicht dauernd


def test_anker_ohne_wirkung_misst_nur():
    rw = anker_regelwerk()
    rw["anker"][0]["wirkt"] = False
    welt = _tierwelt(figur="off", flur="on")
    welt.setze("binary_sensor.napf", "off", T0)
    netz = baue(rw, welt)
    _lauf(netz, welt, 30, 300)
    welt.setze("binary_sensor.napf", "on", s(330))
    netz.rechne_alles(s(330))
    assert len(netz.pruefpunkte) == 1
    assert netz.zustaende["tier_wo"].antwort == "flur"


def test_anker_validierung():
    rw = anker_regelwerk()
    rw["anker"][0]["wert"] = "mond"
    assert any("mond" in f for f in Regelwerk.from_dict(rw).validate())


def test_anker_fuer_frage_und_ortsfrage():
    rw = regelwerk_mit_orten()
    rw["anker"] = [
        {"id": "taste_b", "quelle": "binary_sensor.taste_b", "knoten": "person_raum", "wert": "raum_b"},
        {"id": "taste", "quelle": "binary_sensor.taste_b", "knoten": "mensch_raum_a", "wert": "off"},
    ]
    welt = Welt()
    _orte(welt, a=1, b=0, kamera="off")
    welt.setze("binary_sensor.radar_a", "on", T0)
    welt.setze("binary_sensor.taste_b", "off", T0)
    netz = baue(rw, welt)
    assert netz.orte["person_raum"].antwort == "raum_a"
    welt.setze("binary_sensor.taste_b", "on", s(10))
    netz.rechne_alles(s(10))
    assert {p["knoten"]: p["treffer"] for p in netz.pruefpunkte} == {
        "person_raum": False,
        "mensch_raum_a": False,
    }
    assert netz.orte["person_raum"].antwort == "raum_b"
    assert netz.orte["person_raum"].meldungen == 1


# --- Sensor-Gesundheit ----------------------------------------------------------


def test_gesundheit_zeigt_widerspruch_und_ausfall():
    rw = beispiel_regelwerk()
    welt = Welt()
    welt.setze("binary_sensor.radar_a", "on", T0)
    welt.setze("binary_sensor.kamera_a_tier", "on", T0)  # widerspricht dem Radar und gewinnt
    netz = baue(rw, welt)
    _lauf(netz, welt, 60, 1200, 60)
    je = {g["quelle"]: g for g in netz.gesundheit(s(1200))}
    assert je["binary_sensor.radar_a"]["widerspruch"] == 1.0
    assert je["binary_sensor.kamera_a_tier"]["widerspruch"] == 0.0
    assert je["binary_sensor.radar_a"]["alter_s"] == 1200
    assert je["input_boolean.person_im_bett"]["verfuegbar"] is False


# --- Nachrechner ----------------------------------------------------------------


def radar_regelwerk() -> dict[str, Any]:
    """Radar an spricht für Ja, Radar aus für Nein (sonst hielte die Antwort einfach an)."""
    rw = beispiel_regelwerk()
    rw["hinweise"][0]["punkte_nein"] = -3
    return rw


def _tag(radar_an: tuple[int, int], tage: int) -> list[Meldung]:
    """Jeden Tag ist das Radar zwischen zwei Stunden an."""
    aus = [Meldung(T0 - timedelta(hours=12), "binary_sensor.radar_a", "off")]
    start = T0 - timedelta(hours=12)
    for tag in range(tage):
        aus.append(Meldung(start + timedelta(days=tag, hours=radar_an[0]), "binary_sensor.radar_a", "on"))
        aus.append(Meldung(start + timedelta(days=tag, hours=radar_an[1]), "binary_sensor.radar_a", "off"))
    return aus


def test_nachrechner_kennzahlen():
    rw = Regelwerk.from_dict(radar_regelwerk())
    start = T0 - timedelta(hours=12)
    meldungen = _tag((8, 20), 2)
    wahrheit = [
        {"zeit": start + timedelta(hours=10), "knoten": "mensch_raum_a", "wert": "on"},
        {"zeit": start + timedelta(hours=22), "knoten": "mensch_raum_a", "wert": "on"},
    ]
    lauf = spiele(rw, meldungen, start, start + timedelta(days=2), schritt_s=600, wahrheit=wahrheit)
    k = kennzahlen(lauf)["mensch_raum_a"]
    assert k["wechsel"] == 4 and k["wechsel_pro_tag"] == 2.0
    assert k["zeitanteile"] == {"off": 0.5, "on": 0.5}
    assert k["pruefpunkte"] == 2 and k["treffer"] == 1 and k["treffer_anteil"] == 0.5
    assert k["verzug_s"] == 10 * 3600  # erst am nächsten Morgen wieder „ja“
    assert k["flattern"] == 0


def test_nachrechner_vergleicht_zwei_regelwerke():
    daten = radar_regelwerk()
    start = T0 - timedelta(hours=12)
    meldungen = _tag((8, 20), 2)
    wahrheit = [{"zeit": start + timedelta(hours=22), "knoten": "mensch_raum_a", "wert": "on"}]
    alt = spiele(Regelwerk.from_dict(daten), meldungen, start, start + timedelta(days=2), wahrheit=wahrheit)
    daten["merkmale"] = [
        {"id": "radar_lang", "name": "Radar", "quelle": "binary_sensor.radar_a", "nachwirkung_s": 3 * 3600}
    ]
    daten["hinweise"][0]["quelle"] = "merkmal.radar_lang"
    neu_rw = Regelwerk.from_dict(daten)
    assert neu_rw.validate() == []
    neu = spiele(neu_rw, meldungen, start, start + timedelta(days=2), wahrheit=wahrheit)
    v = vergleiche(alt, neu)["mensch_raum_a"]
    assert v["alt"]["treffer"] == 0 and v["neu"]["treffer"] == 1
    assert v["urteil"] == "besser"
    assert v["anders_anteil"] == 0.125  # 3 von 24 Stunden je Tag


def test_nachrechner_ohne_pruefpunkte_kein_urteil():
    rw = Regelwerk.from_dict(radar_regelwerk())
    start = T0 - timedelta(hours=12)
    lauf = spiele(rw, _tag((8, 20), 1), start, start + timedelta(days=1))
    assert vergleiche(lauf, lauf)["mensch_raum_a"]["urteil"] == "ohne Prüfpunkte nicht messbar"


def test_nachrechner_anker_liefert_pruefpunkte():
    rw = Regelwerk.from_dict(anker_regelwerk())
    start = T0
    meldungen = [
        Meldung(T0, "binary_sensor.tuer", "off"),
        Meldung(T0, "binary_sensor.sender_fern", "off"),
        Meldung(T0, "binary_sensor.figur_innen", "on"),
        Meldung(T0, "binary_sensor.kamera_flur_tier", "off"),
        Meldung(T0, "binary_sensor.napf", "off"),
        Meldung(s(1800), "binary_sensor.napf", "on"),
    ]
    lauf = spiele(rw, meldungen, start, s(3600))
    assert [p["treffer"] for p in lauf.pruefpunkte] == [True]
    assert kennzahlen(lauf)["tier_wo"]["treffer_anteil"] == 1.0


def test_gewohnheiten_aus_dem_verlauf_lernen():
    rw = Regelwerk.from_dict(radar_regelwerk())
    start = T0 - timedelta(hours=12)  # Montag 0 Uhr
    lauf = spiele(rw, _tag((8, 20), 14), start, start + timedelta(days=14), schritt_s=600)
    vorschlaege = lerne_gewohnheiten(lauf, "mensch_raum_a")
    assert {v["tagtyp"] for v in vorschlaege} == {"werktag", "wochenende"}
    werktag = next(v for v in vorschlaege if v["tagtyp"] == "werktag")
    assert werktag["wert"] == "on" and werktag["stunden"][12] == 1.0 and werktag["stunden"][3] == 0.0
    daten = radar_regelwerk() | {"gewohnheiten": vorschlaege}
    assert Regelwerk.from_dict(daten).validate() == []  # Vorschlag passt ins Regelwerk
    kurz = spiele(rw, _tag((8, 20), 2), start, start + timedelta(days=2), schritt_s=600)
    assert lerne_gewohnheiten(kurz, "mensch_raum_a") == []  # zu wenig Verlauf


# --- in Home Assistant ----------------------------------------------------------


async def test_zustandssensor_und_befehle(hass, setup, hass_ws_client, monkeypatch):
    for eid, st in {
        "binary_sensor.tuer": "off",
        "binary_sensor.sender_fern": "off",
        "binary_sensor.figur_innen": "on",
        "binary_sensor.kamera_flur_tier": "off",
        "binary_sensor.napf": "off",
    }.items():
        hass.states.async_set(eid, st)
    await setup(anker_regelwerk())
    sensor = hass.states.get("sensor.homebrain_tier_wo")
    assert sensor is not None and sensor.attributes["options"] == ["innen", "flur", "weg", "unbekannt"]

    hass.states.async_set("binary_sensor.napf", "on")
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "homebrain/pruefpunkte"})
    antwort = (await client.receive_json())["result"]
    assert len(antwort["pruefpunkte"]) == 1 and antwort["je_knoten"]["tier_wo"]["anzahl"] == 1

    await client.send_json_auto_id({"type": "homebrain/melden", "knoten": "tier_wo", "wert": "flur"})
    gemeldet = await client.receive_json()
    assert gemeldet["success"] and gemeldet["result"]["richtig"] == "flur"
    await hass.async_block_till_done()
    assert hass.states.get("sensor.homebrain_tier_wo").state == "flur"
    await client.send_json_auto_id({"type": "homebrain/melden", "knoten": "tier_wo", "wert": "mond"})
    assert (await client.receive_json())["success"] is False

    await client.send_json_auto_id({"type": "homebrain/gesundheit"})
    quellen = {g["quelle"] for g in (await client.receive_json())["result"]}
    assert "binary_sensor.sender_fern" in quellen

    async def lade(_hass, start, _ende, quellen):
        return [Meldung(start, q, "off") for q in quellen] + [
            Meldung(start + timedelta(minutes=5), "binary_sensor.figur_innen", "on")
        ]

    monkeypatch.setattr(ws, "async_lade_meldungen", lade)
    entwurf = anker_regelwerk()
    entwurf["zustaende"][0]["verweildauer_s"] = 900
    await client.send_json_auto_id(
        {"type": "homebrain/nachrechnen", "tage": 0.05, "regelwerk": entwurf, "gewohnheiten": True}
    )
    ergebnis = await client.receive_json()
    assert ergebnis["success"], ergebnis
    r = ergebnis["result"]
    assert r["kennzahlen"]["tier_wo"]["zeitanteile"]["innen"] > 0.5
    assert "urteil" in r["vergleich"]["tier_wo"] or "alt" in r["vergleich"]["tier_wo"]
    assert r["gewohnheiten"] == []  # zu kurz für eine Gewohnheit


async def test_aenderungen_kennen_die_neuen_arten(hass, setup, hass_ws_client):
    await setup(beispiel_regelwerk())
    client = await hass_ws_client(hass)
    gewohnheit = {"id": "abends", "knoten": "mensch_raum_a", "stunden": [0.5] * 24}
    await client.send_json_auto_id(
        {"type": "homebrain/hinzufuegen", "art": "gewohnheit", "eintrag": gewohnheit}
    )
    assert (await client.receive_json())["success"]


# --- unscharfe Vergleiche -------------------------------------------------------


def _hell_regelwerk(unschaerfe: float) -> dict[str, Any]:
    rw = beispiel_regelwerk()
    rw["hinweise"].append(
        {
            "id": "hell",
            "frage": "mensch_raum_a",
            "name": "Licht hell",
            "quelle": "sensor.helligkeit_a",
            "bedingung": {"art": "zahl_ueber", "wert": 20, "unschaerfe": unschaerfe},
            "punkte": 4,
            "punkte_nein": -4,
        }
    )
    return rw


def _punkte_bei(rw: dict[str, Any], helligkeit: str) -> float:
    welt = Welt()
    welt.setze("binary_sensor.radar_a", "off", s(0))
    welt.setze("sensor.helligkeit_a", helligkeit, s(0))
    return baue(rw, welt, s(0)).stand["mensch_raum_a"].ergebnis.punkte


def test_weich_ist_eine_rampe_um_die_grenze():
    assert weich(17.9, 20, 2, True) == 0.0
    assert weich(19, 20, 2, True) == pytest.approx(0.25)
    assert weich(20, 20, 2, True) == pytest.approx(0.5)
    assert weich(22, 20, 2, True) == 1.0
    assert weich(19, 20, 2, False) == pytest.approx(0.75)  # „unter“ ist das Spiegelbild
    assert weich(20.1, 20, 0, True) == 1.0 and weich(19.9, 20, 0, True) == 0.0  # ohne Unschärfe hart


def test_unscharfer_vergleich_zaehlt_anteilig():
    rw = _hell_regelwerk(2)
    mitte = _punkte_bei(rw, "20")  # genau auf der Grenze: sagt nichts
    assert _punkte_bei(rw, "22") - mitte == pytest.approx(4)
    assert _punkte_bei(rw, "21") - mitte == pytest.approx(2)
    assert _punkte_bei(rw, "19") - mitte == pytest.approx(-2)
    assert _punkte_bei(rw, "10") - mitte == pytest.approx(-4)


def test_ohne_unschaerfe_bleibt_der_vergleich_hart():
    rw = _hell_regelwerk(0)
    assert _punkte_bei(rw, "20.1") - _punkte_bei(rw, "19.9") == pytest.approx(8)


def test_unscharf_gilt_auch_fuer_schwellen_auf_schluesse():
    assert richtung(0.7, Bedingung("zahl_ueber", 70, unschaerfe=10)) == pytest.approx(0.5)
    assert richtung(0.75, Bedingung("zahl_ueber", 70, unschaerfe=10)) == pytest.approx(0.75)
    assert richtung(0.75, Bedingung("zahl_ueber", 70)) == 1.0


def test_unschaerfe_validierung():
    rw = _hell_regelwerk(2)
    rw["hinweise"][-1]["bedingung"]["unschaerfe"] = -1
    assert any("unschaerfe" in f for f in Regelwerk.from_dict(rw).validate())
    rw["hinweise"][-1]["bedingung"] = {"art": "zustand_ist", "wert": "on", "unschaerfe": 2}
    assert any("unschaerfe" in f for f in Regelwerk.from_dict(rw).validate())


# --- Kanten mit Voraussetzung (nur_wenn): echtes Netz ---------------------------


def _kette(**mehr: Any) -> dict[str, Any]:
    """„Im Bett“ baut auf „daheim“ auf: Der Bettsensor zählt nur, wenn jemand daheim ist."""
    daten: dict[str, Any] = {
        "fragen": [
            {"id": "daheim", "name": "Daheim", "mindest_hinweise": 0},
            {"id": "im_bett", "name": "Im Bett", "mindest_hinweise": 0},
        ],
        "hinweise": [
            {
                "id": "h_tel",
                "frage": "daheim",
                "quelle": "binary_sensor.telefon",
                "punkte": 4,
                "punkte_nein": -4,
            },
            {
                "id": "h_bett",
                "frage": "im_bett",
                "quelle": "binary_sensor.bett",
                "punkte": 4,
                "punkte_nein": -2,
                "nur_wenn": [{"quelle": "schluss.daheim", "bedingung": AN}],
            },
            {
                "id": "h_fort",
                "frage": "im_bett",
                "quelle": "binary_sensor.auto_fort",
                "punkte": -3,
                "nur_wenn": [
                    {"quelle": "schluss.daheim", "bedingung": {"art": "zustand_ist", "wert": "off"}}
                ],
            },
        ],
    }
    daten.update(mehr)
    return daten


def _beitrag(netz: Netz, frage: str, hinweis: str) -> Any:
    return next(b for b in netz.stand[frage].ergebnis.beitraege if b.hinweis.id == hinweis)


def test_voraussetzung_trifft_zu_kante_zaehlt():
    welt = Welt()
    for e in ("telefon", "bett", "auto_fort"):
        welt.setze(f"binary_sensor.{e}", "on", T0)
    netz = baue(_kette(), welt)
    bett = _beitrag(netz, "im_bett", "h_bett")
    assert not bett.ruht and bett.trifft_zu is True
    assert bett.punkte == pytest.approx(4 * netz.stand["daheim"].ergebnis.wahrscheinlichkeit)
    fort = _beitrag(netz, "im_bett", "h_fort")  # der andere Zweig ruht
    assert fort.ruht and fort.trifft_zu is None and abs(fort.punkte) < 0.1


def test_voraussetzung_trifft_nicht_zu_anderer_zweig():
    welt = Welt()
    welt.setze("binary_sensor.telefon", "off", T0)
    welt.setze("binary_sensor.bett", "on", T0)
    welt.setze("binary_sensor.auto_fort", "on", T0)
    netz = baue(_kette(), welt)
    assert _beitrag(netz, "im_bett", "h_bett").ruht  # Bettsensor uninteressant: niemand daheim
    fort = _beitrag(netz, "im_bett", "h_fort")
    assert not fort.ruht and fort.punkte < -2.5
    assert netz.stand["im_bett"].ergebnis.wahrscheinlichkeit < 0.2


def test_voraussetzung_unbekannt_ist_kein_nein():
    welt = Welt()
    welt.setze("binary_sensor.bett", "on", T0)
    daten = _kette()
    daten["fragen"][0]["mindest_hinweise"] = 1  # ohne Telefon: „daheim“ weiß nicht
    netz = baue(daten, welt)
    bett = _beitrag(netz, "im_bett", "h_bett")
    assert bett.ruht and bett.punkte == 0 and bett.trifft_zu is None
    # eine ruhende Kante ist keine verfügbare Quelle und fehlt nicht im Grund
    daten["fragen"][1]["mindest_hinweise"] = 1
    netz = baue(daten, welt)
    stand = netz.stand["im_bett"]
    assert not stand.ergebnis.daten_ok
    assert "nicht verfügbar" not in stand.ergebnis.grund(stand.frage, False)
    assert stand.attribute()["hinweise"][0]["ruht"] is True


def test_voraussetzung_im_regelwerk():
    rw = Regelwerk.from_dict(_kette())
    assert rw.validate() == []
    ordnung, fehler = rw.reihenfolge()
    assert not fehler and ordnung.index(("frage", "daheim")) < ordnung.index(("frage", "im_bett"))
    assert rw.to_dict()["hinweise"][1]["nur_wenn"][0]["quelle"] == "schluss.daheim"
    # Entität als Voraussetzung wird abonniert
    daten = _kette()
    daten["hinweise"][1]["nur_wenn"] = [{"quelle": "binary_sensor.nacht"}]
    assert "binary_sensor.nacht" in Regelwerk.from_dict(daten).quellen()
    # Kreis über die Voraussetzung
    daten = _kette()
    daten["hinweise"][0]["nur_wenn"] = [{"quelle": "schluss.im_bett"}]
    assert any("Kreis" in f for f in Regelwerk.from_dict(daten).validate())
    # Verweis ins Leere und zu viele
    daten = _kette()
    daten["hinweise"][1]["nur_wenn"] = [{"quelle": "schluss.gibts_nicht"}] * 4
    fehler = Regelwerk.from_dict(daten).validate()
    assert any("gibts_nicht" in f for f in fehler) and any("höchstens" in f for f in fehler)
