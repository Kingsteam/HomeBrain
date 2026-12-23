"""Der Stand übersteht einen Neustart (alle Geräte simuliert, keine Hausdaten)."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import json
from typing import Any

from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.homebrain.const import STAND_MAX_S, STAND_TAKT_S, STORE_KEY_STAND
from custom_components.homebrain.rechner import Netz
from custom_components.homebrain.regelwerk import Regelwerk
from custom_components.homebrain.sicherung import sichere

T0 = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)
MASCHINE = "sensor.maschine_leistung"
BETT = "binary_sensor.bett"
KAMERA = "binary_sensor.kamera"
AN = {"art": "zustand_ist", "wert": "on"}


@dataclass
class Z:
    state: str
    last_changed: datetime
    attributes: dict[str, Any] = field(default_factory=dict)

    @property
    def last_updated(self) -> datetime:
        return self.last_changed


def regelwerk() -> dict[str, Any]:
    return {
        "version": 1,
        "raeume": [
            {"id": "raum_a", "name": "Raum A", "belegt": "binary_sensor.belegt_a"},
            {"id": "raum_b", "name": "Raum B", "belegt": "binary_sensor.belegt_b"},
        ],
        "ortsfragen": [{"id": "person_raum", "name": "Raum Person", "art": "person", "mindestdauer_s": 0}],
        "merkmale": [
            {
                "id": "gelaufen",
                "name": "Maschine lief",
                "quelle": MASCHINE,
                "bedingung": {"art": "zahl_ueber", "wert": 300},
                "nachwirkung_s": 172800,
            },
            {
                "id": "oft",
                "name": "Zweimal gesehen",
                "art": "zaehler",
                "quelle": KAMERA,
                "bedingung": AN,
                "anzahl": 2,
                "innerhalb_s": 3600,
            },
            {
                "id": "ablauf",
                "name": "Erst Bett, dann Kamera",
                "art": "folge",
                "teile": [
                    {"name": "Bett", "quelle": BETT, "bedingung": AN},
                    {"name": "Kamera", "quelle": KAMERA, "bedingung": AN},
                ],
                "innerhalb_s": 600,
                "nachwirkung_s": 60,
            },
        ],
        "fragen": [
            {"id": "waesche", "name": "Wäsche da", "startwert": -3, "mindestdauer_s": 0},
            {"id": "liegt", "name": "Liegt im Bett", "startwert": -2, "mindestdauer_s": 0},
            {"id": "lange", "name": "Liegt schon lange", "startwert": -2, "mindestdauer_s": 0},
        ],
        "hinweise": [
            {
                "id": "h_gelaufen",
                "frage": "waesche",
                "name": "Maschine lief",
                "quelle": "merkmal.gelaufen",
                "bedingung": AN,
                "punkte": 6,
            },
            {
                "id": "h_bett",
                "frage": "liegt",
                "name": "Bett belegt",
                "quelle": BETT,
                "bedingung": AN,
                "punkte": 5,
            },
            {
                "id": "h_lange",
                "frage": "lange",
                "name": "Bett lange belegt",
                "quelle": BETT,
                "bedingung": AN | {"seit_mindestens_s": 600},
                "punkte": 5,
            },
        ],
        "zustaende": [
            {
                "id": "kessel",
                "name": "Kessel",
                "werte": ["kalt", "heiss"],
                "verweildauer_s": 86400,
                "takt_s": 600,
                "beobachtungen": [
                    {
                        "id": "b_kamera",
                        "name": "Kamera",
                        "wert": "heiss",
                        "quelle": KAMERA,
                        "bedingung": AN,
                        "trifft": 0.95,
                        "sonst": 0.5,
                    }
                ],
            }
        ],
    }


class Haus:
    """Simulierte Quellen und ein Netz, das man anhalten und neu starten kann."""

    def __init__(self, rw: dict[str, Any] | None = None) -> None:
        self.rw = rw or regelwerk()
        self.jetzt = T0
        self.welt: dict[str, Z] = {}
        for q in (BETT, KAMERA, "binary_sensor.belegt_a", "binary_sensor.belegt_b"):
            self.welt[q] = Z("off", T0)
        self.welt[MASCHINE] = Z("1", T0)
        self.netz = self._neu()
        self.netz.starte(self.jetzt)

    def _neu(self) -> Netz:
        rw = Regelwerk.from_dict(copy.deepcopy(self.rw))
        assert rw.validate() == []
        return Netz(rw, self.welt.get)

    def melde(self, quelle: str, wert: str) -> None:
        self.welt[quelle] = Z(wert, self.jetzt)
        self.netz.rechne_alles(self.jetzt)

    def warte(self, sekunden: float) -> None:
        self.jetzt += timedelta(seconds=sekunden)
        self.netz.rechne_alles(self.jetzt)

    def neustart(self, auszeit_s: float = 60, quellen_da: bool = True, rw: dict | None = None) -> None:
        """Wie Home Assistant: Stand sichern, Pause, alle `last_changed` neu."""
        stand = json.loads(json.dumps(sichere(self.netz, self.jetzt)))
        self.rw = rw or self.rw
        self.jetzt += timedelta(seconds=auszeit_s)
        self.vorher = {q: z.state for q, z in self.welt.items()}
        for q, wert in self.vorher.items():
            self.welt[q] = Z(wert if quellen_da else "unavailable", self.jetzt)
        self.netz = self._neu()
        self.netz.starte(self.jetzt, stand)

    def quellen_zurueck(self) -> None:
        for q, wert in self.vorher.items():
            self.melde(q, wert)

    def ist(self, knoten: str) -> Any:
        return self.netz.antwort(knoten)["antwort"]


def test_nachwirkung_laeuft_ueber_den_neustart_weiter():
    h = Haus()
    h.melde(MASCHINE, "1400")
    h.warte(3600)
    h.melde(MASCHINE, "1")
    h.warte(40 * 3600)
    h.neustart(1800)
    assert h.ist("waesche") is True
    h.warte(7 * 3600)  # zusammen 47,5 Stunden
    assert h.ist("waesche") is True
    h.warte(3600)  # 48,5 Stunden: vorbei, die Auszeit hat mitgezählt
    assert h.ist("waesche") is False


def test_neustart_waehrend_die_quelle_zutrifft_verlaengert_nichts():
    h = Haus()
    h.melde(MASCHINE, "1400")
    h.neustart(20 * 3600)
    h.melde(MASCHINE, "1")
    h.warte(29 * 3600)
    assert h.ist("waesche") is True  # beim Start lief sie noch: ab da 48 Stunden

    h = Haus()
    h.melde(MASCHINE, "1400")
    h.neustart(20 * 3600, quellen_da=False)
    h.melde(MASCHINE, "1")
    h.warte(29 * 3600)
    assert h.ist("waesche") is False  # zuletzt gesehen vor 49 Stunden


def test_mehrere_neustarts_hintereinander():
    h = Haus()
    h.melde(MASCHINE, "1400")
    h.melde(MASCHINE, "1")
    for _ in range(5):
        h.neustart(120)
        h.warte(3600)
    assert h.ist("waesche") is True


def test_zustandsknoten_behaelt_seinen_wert():
    h = Haus()
    h.melde(KAMERA, "on")
    h.warte(1)
    h.netz.bestaetige("kessel", "heiss", h.jetzt)
    h.warte(10)
    h.warte(10)
    vorher = h.netz.zustaende["kessel"].filter.anteile()["heiss"]
    assert h.ist("kessel") == "heiss"
    h.neustart(60)
    assert h.ist("kessel") == "heiss"
    # die anhaltende Beobachtung zählt nach dem Neustart nicht noch einmal voll
    assert h.netz.zustaende["kessel"].filter.anteile()["heiss"] == pytest.approx(vorher, abs=0.02)


def test_zaehler_und_folge_merken_sich_ereignisse():
    h = Haus()
    h.melde(KAMERA, "on")
    h.melde(KAMERA, "off")
    h.neustart(60)
    assert h.ist("oft") == "off"  # der Neustart selbst ist kein Ereignis
    h.warte(5)
    h.melde(KAMERA, "on")
    assert h.ist("oft") == "on"

    h = Haus()
    h.melde(BETT, "on")
    h.melde(BETT, "off")
    h.neustart(60)
    h.warte(5)
    h.melde(KAMERA, "on")
    assert h.ist("ablauf") == "on"


def test_erkannter_ablauf_feuert_nach_dem_neustart_nicht_noch_einmal():
    h = Haus()
    h.melde(BETT, "on")
    h.warte(5)
    h.melde(KAMERA, "on")
    assert h.ist("ablauf") == "on"
    h.warte(120)
    assert h.ist("ablauf") == "off"
    h.neustart(60, quellen_da=False)
    assert h.ist("ablauf") == "off"
    h.quellen_zurueck()
    h.warte(5)
    assert h.ist("ablauf") == "off"


def test_keine_flanke_solange_quellen_fehlen():
    h = Haus()
    h.melde(BETT, "on")
    h.warte(700)
    seit = h.netz.stand["liegt"].zustand.seit
    assert (h.ist("liegt"), h.ist("lange")) == (True, True)
    h.neustart(60, quellen_da=False)
    for _ in range(5):
        assert (h.ist("liegt"), h.ist("lange")) == (True, True)
        assert "Bett belegt" in h.netz.antwort("liegt")["grund"]
        h.warte(10)
    h.quellen_zurueck()
    # auch „seit mindestens 10 Minuten“ beginnt nicht von vorn
    assert (h.ist("liegt"), h.ist("lange")) == (True, True)
    assert h.netz.stand["liegt"].zustand.seit == seit
    assert h.netz.halten_bis is None


def test_gewartet_wird_nur_begrenzt_und_nur_wo_noetig():
    h = Haus()
    h.melde(BETT, "on")
    h.neustart(60, quellen_da=False)
    h.melde(MASCHINE, "1400")  # diese Quelle ist da: sofort reagieren
    assert h.ist("waesche") is True
    assert h.ist("liegt") is True
    h.warte(601)
    assert h.ist("liegt") is False  # Quelle kommt nicht wieder: wie sonst ohne Daten


def test_quelle_fehlte_schon_vorher_dann_nicht_warten():
    h = Haus()
    h.melde(BETT, "unavailable")
    h.neustart(60)
    assert h.netz.halten_bis is None


def test_geaendert_waehrend_der_auszeit():
    h = Haus()
    h.melde(BETT, "on")
    h.warte(700)
    h.neustart(60, quellen_da=False)
    h.melde(BETT, "off")
    assert (h.ist("liegt"), h.ist("lange")) == (False, False)
    h.melde(BETT, "on")
    assert (h.ist("liegt"), h.ist("lange")) == (True, False)  # neu belegt: „lange“ zählt neu


def test_ort_und_gedaechtnis_bleiben():
    h = Haus()
    h.melde("binary_sensor.belegt_a", "on")
    assert h.ist("person_raum") == "raum_a"
    h.melde("binary_sensor.belegt_a", "off")
    h.neustart(60, quellen_da=False)
    assert h.ist("person_raum") == "raum_a"
    h.quellen_zurueck()
    assert h.ist("person_raum") == "raum_a"


def test_geaendertes_regelwerk_beginnt_nur_im_betroffenen_knoten_neu():
    h = Haus()
    h.melde(MASCHINE, "1400")
    h.melde(MASCHINE, "1")
    h.netz.bestaetige("kessel", "heiss", h.jetzt)
    h.warte(10)
    rw = regelwerk()
    rw["version"] = 2
    rw["zustaende"][0]["werte"] = ["kalt", "warm", "heiss"]
    h.neustart(1, rw=rw)
    assert h.ist("waesche") is True
    assert h.ist("kessel") != "heiss"

    rw = regelwerk()
    rw["merkmale"][0]["bedingung"] = {"art": "zahl_ueber", "wert": 5000}
    h.neustart(1, rw=rw)
    assert h.ist("waesche") is False


def test_zu_alter_stand_wird_verworfen():
    h = Haus()
    h.netz.bestaetige("kessel", "heiss", h.jetzt)
    h.warte(1)
    h.neustart(STAND_MAX_S + 60)
    assert h.ist("kessel") != "heiss"


def test_lange_auszeit_behaelt_erinnerung_aber_nicht_die_antwort():
    h = Haus()
    h.melde(BETT, "on")
    h.melde(MASCHINE, "1400")
    h.melde(MASCHINE, "1")
    h.neustart(10 * 3600, quellen_da=False)
    assert h.ist("waesche") is True
    assert h.ist("liegt") is False


@pytest.mark.parametrize(
    "stand",
    [
        {},
        [],
        "x",
        {"format": 99, "zeit": T0.isoformat()},
        {"format": 1, "zeit": "gestern"},
        {"format": 1, "zeit": T0.isoformat()},
        {"format": 1, "zeit": T0.isoformat(), "merkmale": [], "fragen": {"liegt": {}}, "seit": 3},
        {"format": 1, "zeit": T0.isoformat(), "zustaende": {"kessel": {"bauart": None, "p": "x"}}},
    ],
)
def test_beschaedigter_stand_stoert_nie(stand):
    h = Haus()
    netz = h._neu()
    netz.starte(h.jetzt, stand)
    assert netz.antwort("liegt")["antwort"] is False
    assert netz.antwort("kessel")["antwort"] != "heiss"


def test_ja_schneller_als_nein():
    rw = regelwerk()
    rw["fragen"][1] |= {"mindestdauer_s": 60, "mindestdauer_ja_s": 3}
    h = Haus(rw)
    h.melde(BETT, "on")
    h.warte(2)
    assert h.ist("liegt") is False
    h.warte(1)
    assert h.ist("liegt") is True
    h.melde(BETT, "off")
    h.warte(59)
    assert h.ist("liegt") is True
    h.warte(1)
    assert h.ist("liegt") is False
    assert Regelwerk.from_dict(regelwerk()).fragen[1].wartezeit(True) == 0


# --- in Home Assistant ---------------------------------------------------------------


async def _quellen(hass, **werte: str) -> None:
    welt = {MASCHINE: "1", BETT: "off", KAMERA: "off"} | {
        "binary_sensor.belegt_a": "off",
        "binary_sensor.belegt_b": "off",
    }
    for q, w in (welt | {q.replace("__", "."): w for q, w in werte.items()}).items():
        hass.states.async_set(q, w)
    await hass.async_block_till_done()


async def test_neu_laden_behaelt_gedaechtnis_ohne_flanke(hass, setup):
    await _quellen(hass)
    entry = await setup(regelwerk())
    hass.states.async_set(MASCHINE, "1400")
    await hass.async_block_till_done()
    hass.states.async_set(MASCHINE, "1")
    await hass.async_block_till_done()
    eid = "binary_sensor.homebrain_waesche"
    assert hass.states.get(eid).state == "on"
    gesehen: list[str] = []
    hass.bus.async_listen(
        "state_changed",
        lambda e: gesehen.append(e.data["new_state"].state) if e.data["entity_id"] == eid else None,
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(eid).state == "on"
    assert "off" not in gesehen and "unknown" not in gesehen


async def test_start_ohne_quellen_zeigt_den_alten_stand(hass, hass_storage, setup):
    """Home Assistant fährt hoch, die Quellen melden sich erst später."""
    await _quellen(hass, binary_sensor__bett="on")
    entry = await setup(regelwerk())
    assert hass.states.get("binary_sensor.homebrain_liegt").state == "on"
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[STORE_KEY_STAND]["data"]["fragen"]["liegt"]["antwort"] is True
    hass.states.async_set(BETT, "unavailable")
    hass.set_state(CoreState.starting)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_liegt").state == "on"
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.homebrain_liegt").state == "on"
    kern = entry.runtime_data.kern
    assert (kern.halten_bis - datetime.now(UTC)).total_seconds() <= 30


async def test_sichert_im_betrieb_und_beim_beenden(hass, hass_storage, setup):
    await _quellen(hass)
    entry = await setup(regelwerk())
    async_fire_time_changed(hass, datetime.now(UTC) + timedelta(seconds=STAND_TAKT_S + 1))
    await hass.async_block_till_done()
    assert hass_storage[STORE_KEY_STAND]["data"]["fragen"]["liegt"]["antwort"] is False
    hass.states.async_set(BETT, "on")
    await hass.async_block_till_done()
    hass.set_state(CoreState.stopping)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    hass.states.async_set(BETT, "unavailable")  # Quellen gehen beim Beenden verloren
    await hass.async_block_till_done()
    hass.set_state(CoreState.final_write)
    hass.bus.async_fire("homeassistant_final_write")
    await hass.async_block_till_done()
    assert hass_storage[STORE_KEY_STAND]["data"]["fragen"]["liegt"]["antwort"] is True
    assert not entry.runtime_data.kern._abmelden
    hass.set_state(CoreState.running)
