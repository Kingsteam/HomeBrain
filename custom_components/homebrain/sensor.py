"""Diagnose: Rechenzeit, Zahl der Fragen, Version des Regelwerks."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeBrainConfigEntry
from .const import SIGNAL_DIAGNOSE
from .core import HomeBrainKern
from .entity import geraet_diagnose


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HomeBrainConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    kern = entry.runtime_data.kern
    async_add_entities(
        [
            Rechenzeit(entry.entry_id, kern),
            RegelwerkVersion(entry.entry_id, kern),
        ]
    )


class _Diagnose(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry_id: str, kern: HomeBrainKern, schluessel: str) -> None:
        self._kern = kern
        self._attr_unique_id = f"{entry_id}_{schluessel}"
        self._attr_translation_key = schluessel
        self._attr_device_info = geraet_diagnose(entry_id)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_DIAGNOSE, self._aktualisiert))

    @callback
    def _aktualisiert(self) -> None:
        self.async_write_ha_state()


class Rechenzeit(_Diagnose):
    """Dauer der letzten Rechnung einer Frage."""

    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, entry_id: str, kern: HomeBrainKern) -> None:
        super().__init__(entry_id, kern, "rechenzeit")

    @property
    def native_value(self) -> float:
        return round(self._kern.rechenzeit_ms, 3)


class RegelwerkVersion(_Diagnose):
    """Version des Regelwerks, dazu Fragen und Hinweise als Attribute."""

    def __init__(self, entry_id: str, kern: HomeBrainKern) -> None:
        super().__init__(entry_id, kern, "regelwerk_version")

    @property
    def native_value(self) -> int:
        return self._kern.regelwerk.version

    @property
    def extra_state_attributes(self) -> dict[str, int]:
        rw = self._kern.regelwerk
        return {"fragen": len(rw.fragen), "hinweise": len(rw.hinweise)}
