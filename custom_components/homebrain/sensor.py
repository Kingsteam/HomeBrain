"""Diagnose: Rechenzeit, Zahl der Fragen, Version des Regelwerks.

Wird nur alle 5 Minuten aktualisiert, damit die Datenbank nicht bei jeder
Rechnung einen neuen Wert bekommt.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HomeBrainConfigEntry
from .const import DOMAIN, ORT_UNBEKANNT, ORT_WEG, SIGNAL_FRAGE
from .core import HomeBrainKern
from .entity import geraet_diagnose, geraet_fuer_bereich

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
            *(OrtSensor(hass, entry.entry_id, kern, o.id) for o in kern.aktive_ortsfragen),
            *(ZustandSensor(hass, entry.entry_id, kern, z) for z in kern.zustaende),
        ]
    )


class OrtSensor(RestoreEntity, SensorEntity):
    """In welchem Raum ist …? Zustand: Raum-Kennung, „weg“ oder „unbekannt“."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:map-marker-radius-outline"
    # Kandidatenliste ändert sich oft: nicht in die Datenbank.
    _unrecorded_attributes = frozenset({"kandidaten", "grund"})

    def __init__(self, hass: HomeAssistant, entry_id: str, kern: HomeBrainKern, ortsfrage_id: str) -> None:
        self._kern = kern
        self._id = ortsfrage_id
        frage = kern.orte[ortsfrage_id].frage
        self._attr_unique_id = f"{entry_id}_{ortsfrage_id}"
        self.entity_id = f"sensor.{DOMAIN}_{ortsfrage_id}"
        self._attr_name = frage.name
        self._attr_device_info = geraet_fuer_bereich(hass, entry_id, None)
        self._attr_options = [r.id for r in kern.regelwerk.raeume] + [ORT_WEG, ORT_UNBEKANNT]

    async def async_added_to_hass(self) -> None:
        if (alt := await self.async_get_last_state()) is not None and alt.state in self._attr_options:
            self._kern.ort_wiederherstellen(self._id, alt.state, alt.last_changed)
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_FRAGE.format(self._id), self._neu))

    @callback
    def _neu(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        return self._kern.orte[self._id].antwort

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._kern.orte[self._id].attribute()


class ZustandSensor(SensorEntity):
    """Zustandsknoten: welcher der Werte gilt gerade? Sonst „unbekannt“."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_icon = "mdi:state-machine"
    _unrecorded_attributes = frozenset({"kandidaten", "grund", "ursachen"})

    def __init__(self, hass: HomeAssistant, entry_id: str, kern: HomeBrainKern, zustand_id: str) -> None:
        self._kern = kern
        self._id = zustand_id
        knoten = kern.zustaende[zustand_id].knoten
        self._attr_unique_id = f"{entry_id}_{zustand_id}"
        self.entity_id = f"sensor.{DOMAIN}_{zustand_id}"
        self._attr_name = knoten.name
        self._attr_device_info = geraet_fuer_bereich(hass, entry_id, None)
        self._attr_options = [*knoten.werte, ORT_UNBEKANNT]

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_FRAGE.format(self._id), self._neu))

    @callback
    def _neu(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> str:
        return self._kern.zustaende[self._id].antwort

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._kern.zustaende[self._id].attribute()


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
