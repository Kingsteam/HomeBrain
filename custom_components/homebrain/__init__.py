"""HomeBrain: ein Weltmodell des Hauses für Home Assistant.

Beantwortet Fragen wie „Ist jemand im Wohnzimmer?“ mit Ja/Nein, Sicherheit
und Grund. Schaltet selbst nichts.
"""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, STORE_KEY, STORE_VERSION
from .core import HomeBrainKern
from .regelwerk import Regelwerk
from .services import async_setup_services
from .websocket import async_setup_websocket

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.SENSOR]


@dataclass
class HomeBrainDaten:
    """Laufzeitdaten der Integration."""

    kern: HomeBrainKern
    store: Store


type HomeBrainConfigEntry = ConfigEntry[HomeBrainDaten]


async def async_lade_regelwerk(store: Store) -> Regelwerk:
    daten = await store.async_load()
    return Regelwerk.from_dict(daten) if daten else Regelwerk()


async def async_setup_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> bool:
    store: Store = Store(hass, STORE_VERSION, STORE_KEY)
    regelwerk = await async_lade_regelwerk(store)
    kern = HomeBrainKern(hass, regelwerk)
    kern.async_start()
    entry.runtime_data = HomeBrainDaten(kern=kern, store=store)
    async_setup_services(hass)
    async_setup_websocket(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        entry.runtime_data.kern.async_stop()
    return ok


def eintrag(hass: HomeAssistant) -> HomeBrainConfigEntry | None:
    """Den (einzigen) geladenen Eintrag finden."""
    for e in hass.config_entries.async_loaded_entries(DOMAIN):
        return e
    return None
