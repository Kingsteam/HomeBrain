"""HomeBrain: ein Weltmodell des Hauses für Home Assistant.

Beantwortet Fragen wie „Ist jemand im Wohnzimmer?“ mit Ja/Nein, Sicherheit
und Grund. Schaltet selbst nichts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN,
    MAX_PRUEFPUNKTE,
    MAX_RUECKMELDUNGEN,
    STAND_TAKT_S,
    STORE_KEY,
    STORE_KEY_EINSTELLUNGEN,
    STORE_KEY_KI_DIENSTE,
    STORE_KEY_PRUEFPUNKTE,
    STORE_KEY_RUECKMELDUNGEN,
    STORE_KEY_STAND,
    STORE_KEY_VERLAUF,
    STORE_VERSION,
)
from .core import HomeBrainKern
from .melder import Melder
from .panel import async_panel_anmelden, panel_abmelden
from .regelwerk import Regelwerk
from .services import async_setup_services
from .websocket import async_setup_websocket

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


@dataclass
class HomeBrainDaten:
    """Laufzeitdaten der Integration."""

    kern: HomeBrainKern
    store: Store
    rueckmeldungen_store: Store | None = None
    rueckmeldungen: list[dict[str, Any]] = field(default_factory=list)
    verlauf_store: Store | None = None
    verlauf: list[dict[str, Any]] = field(default_factory=list)
    pruefpunkte_store: Store | None = None
    pruefpunkte: list[dict[str, Any]] = field(default_factory=list)
    # eigene KI-Dienste (mit Token, nur in .storage) und der zuletzt gewählte Dienst
    ki_store: Store | None = None
    ki: dict[str, Any] = field(default_factory=lambda: {"dienste": [], "standard": "ha", "woerter": []})
    melder: Melder | None = None
    # Gedächtnis aller Knoten, damit es einen Neustart übersteht
    stand_store: Store | None = None

    def pruefpunkt_merken(self, eintrag: dict[str, Any]) -> None:
        """Ein sicherer Moment: Vermutung, Wahrheit und Kanten-Werte festhalten (Lerndaten)."""
        self.pruefpunkte.append(eintrag)
        del self.pruefpunkte[:-MAX_PRUEFPUNKTE]
        if self.pruefpunkte_store is not None:
            self.pruefpunkte_store.async_delay_save(lambda: self.pruefpunkte, 30)

    def rueckmeldung_merken(self, eintrag: dict[str, Any]) -> None:
        self.rueckmeldungen.append(eintrag)
        del self.rueckmeldungen[:-MAX_RUECKMELDUNGEN]
        if self.rueckmeldungen_store is not None:
            self.rueckmeldungen_store.async_delay_save(lambda: self.rueckmeldungen, 10)


type HomeBrainConfigEntry = ConfigEntry[HomeBrainDaten]


async def async_lade_regelwerk(store: Store) -> Regelwerk:
    daten = await store.async_load()
    return Regelwerk.from_dict(daten) if daten else Regelwerk()


async def async_setup_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> bool:
    store: Store = Store(hass, STORE_VERSION, STORE_KEY)
    regelwerk = await async_lade_regelwerk(store)
    rm_store: Store = Store(hass, STORE_VERSION, STORE_KEY_RUECKMELDUNGEN)
    rueckmeldungen = await rm_store.async_load() or []
    kern = HomeBrainKern(hass, regelwerk)
    stand_store: Store = Store(hass, STORE_VERSION, STORE_KEY_STAND)
    kern.async_start(await _async_lade_stand(stand_store))
    p_store: Store = Store(hass, STORE_VERSION, STORE_KEY_PRUEFPUNKTE)
    pruefpunkte = await p_store.async_load() or []
    for r in [*rueckmeldungen, *pruefpunkte]:
        knoten = r.get("knoten") or r.get("ortsfrage", "")
        if stand := kern.orte.get(knoten) or kern.zustaende.get(knoten):
            stand.meldungen += 1
            stand.treffer += int(r.get("vermutung") == r.get("richtig"))
    v_store: Store = Store(hass, STORE_VERSION, STORE_KEY_VERLAUF)
    verlauf = await v_store.async_load() or []
    daten = HomeBrainDaten(kern, store, rm_store, rueckmeldungen, v_store, verlauf, p_store, pruefpunkte)
    kern.bei_pruefpunkt = daten.pruefpunkt_merken
    daten.ki_store = Store(hass, STORE_VERSION, STORE_KEY_KI_DIENSTE)
    daten.ki = daten.ki | (await daten.ki_store.async_load() or {})
    e_store: Store = Store(hass, STORE_VERSION, STORE_KEY_EINSTELLUNGEN)
    daten.melder = Melder(hass, daten, e_store, await e_store.async_load() or {})
    daten.melder.async_start()
    daten.stand_store = stand_store
    entry.runtime_data = daten
    _stand_laufend_sichern(hass, entry)
    async_setup_services(hass)
    async_setup_websocket(hass)
    await async_panel_anmelden(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_lade_stand(store: Store) -> dict[str, Any] | None:
    """Stand von vor dem Neustart. Eine unlesbare Datei darf HomeBrain nie am Start hindern."""
    try:
        return await store.async_load()
    except (HomeAssistantError, NotImplementedError):
        _LOGGER.warning("Gesicherter Stand nicht lesbar, das Gedächtnis beginnt neu")
        return None


@callback
def _stand_laufend_sichern(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> None:
    """Alle paar Minuten (falls der Strom ausfällt) und beim Beenden von Home Assistant."""
    daten = entry.runtime_data
    store = daten.stand_store
    assert store is not None

    async def _sichern(_now: datetime) -> None:
        await store.async_save(daten.kern.stand_sichern())

    @callback
    def _beenden(_event: Event) -> None:
        # Sofort festhalten und aufhören zu rechnen: Gleich verschwinden die Quellen der Reihe nach.
        stand = daten.kern.stand_sichern()
        daten.kern.async_stop()
        store.async_delay_save(lambda: stand, 0)

    entry.async_on_unload(async_track_time_interval(hass, _sichern, timedelta(seconds=STAND_TAKT_S)))
    entry.async_on_unload(hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, _beenden))


async def async_unload_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        stand = entry.runtime_data.kern.stand_sichern()
        entry.runtime_data.kern.async_stop()
        if entry.runtime_data.stand_store is not None:
            await entry.runtime_data.stand_store.async_save(stand)
        if entry.runtime_data.melder is not None:
            entry.runtime_data.melder.async_stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> None:
    panel_abmelden(hass)


def eintrag(hass: HomeAssistant) -> HomeBrainConfigEntry | None:
    """Den (einzigen) geladenen Eintrag finden."""
    for e in hass.config_entries.async_loaded_entries(DOMAIN):
        return e
    return None
