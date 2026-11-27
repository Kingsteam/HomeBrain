"""Gemeinsames für die Entitäten: ein Gerät je Bereich."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN, NAME


def geraet_fuer_bereich(hass: HomeAssistant, entry_id: str, bereich: str | None) -> DeviceInfo:
    """Ein HomeBrain-Gerät je Bereich (Abschnitt 9 im Konzept), dazu „Haus“."""
    if bereich:
        area = ar.async_get(hass).async_get_area(bereich)
        name = f"{NAME} {area.name}" if area else f"{NAME} {bereich}"
        kennung = f"{entry_id}_bereich_{bereich}"
    else:
        name, kennung = f"{NAME} Haus", f"{entry_id}_haus"
    return DeviceInfo(
        identifiers={(DOMAIN, kennung)},
        name=name,
        manufacturer=NAME,
        entry_type=DeviceEntryType.SERVICE,
        suggested_area=area.name if bereich and area else None,
    )


def geraet_diagnose(entry_id: str) -> DeviceInfo:
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_diagnose")},
        name=f"{NAME} Diagnose",
        manufacturer=NAME,
        entry_type=DeviceEntryType.SERVICE,
    )
