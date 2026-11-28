"""Eine Ja/Nein-Entität je Frage."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeBrainConfigEntry
from .const import DOMAIN, SIGNAL_FRAGE
from .core import HomeBrainKern
from .entity import geraet_fuer_bereich
from .regelwerk import Frage


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeBrainConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    kern = entry.runtime_data.kern
    async_add_entities(FrageSensor(hass, entry.entry_id, kern, f) for f in kern.aktive_fragen)


class FrageSensor(BinarySensorEntity):
    """An = Ja, aus = Nein. Sicherheit und Grund als Attribute."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # Die Hinweisliste kann lang werden: nicht in die Datenbank (Recorder).
    _unrecorded_attributes = frozenset({"hinweise"})

    def __init__(self, hass: HomeAssistant, entry_id: str, kern: HomeBrainKern, frage: Frage) -> None:
        self._kern = kern
        self._frage = frage
        self._attr_unique_id = f"{entry_id}_{frage.id}"
        # Feste, klar erkennbare Kennung, unabhängig von Gerät und Name.
        self.entity_id = f"binary_sensor.{DOMAIN}_{frage.id}"
        self._attr_name = frage.name
        self._attr_device_info = geraet_fuer_bereich(hass, entry_id, frage.bereich)
        self._attr_icon = "mdi:head-lightbulb-outline"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_FRAGE.format(self._frage.id), self._aktualisiert)
        )

    @callback
    def _aktualisiert(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool | None:
        stand = self._kern.stand.get(self._frage.id)
        return stand.antwort if stand else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        stand = self._kern.stand.get(self._frage.id)
        return stand.attribute() if stand else {}
