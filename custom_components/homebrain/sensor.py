"""Diagnose: Rechenzeit, Zahl der Fragen, Version des Regelwerks.

Wird nur alle 5 Minuten aktualisiert, damit die Datenbank nicht bei jeder
Rechnung einen neuen Wert bekommt.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HomeBrainConfigEntry
from .const import DOMAIN
from .core import HomeBrainKern
from .entity import geraet_diagnose

SCAN_INTERVAL = timedelta(minutes=5)
PARALLEL_UPDATES = 0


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
    _attr_should_poll = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry_id: str, kern: HomeBrainKern, schluessel: str) -> None:
        self._kern = kern
        self._attr_unique_id = f"{entry_id}_{schluessel}"
        self._attr_translation_key = schluessel
        self.entity_id = f"sensor.{DOMAIN}_{schluessel}"
        self._attr_device_info = geraet_diagnose(entry_id)


class Rechenzeit(_Diagnose):
    """Längste Rechnung einer Frage in den letzten 5 Minuten."""

    _attr_native_unit_of_measurement = UnitOfTime.MILLISECONDS
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 2

    def __init__(self, entry_id: str, kern: HomeBrainKern) -> None:
        super().__init__(entry_id, kern, "rechenzeit")

    async def async_update(self) -> None:
        self._attr_native_value = round(self._kern.rechenzeit_abholen(), 3)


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
