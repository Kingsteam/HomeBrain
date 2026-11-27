"""Gemeinsame Test-Hilfen. Alle Geräte sind simuliert (Zustände per hass.states)."""

from __future__ import annotations

from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homebrain.const import DOMAIN, STORE_KEY


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def beispiel_regelwerk() -> dict[str, Any]:
    """Ein allgemeines Beispiel ohne Hausdaten: Mensch im Raum, Hund zählt nicht."""
    return {
        "version": 1,
        "fragen": [
            {
                "id": "mensch_raum_a",
                "name": "Mensch in Raum A",
                "startwert": 0,
                "kippen_ja": 60,
                "kippen_nein": 40,
                "mindestdauer_s": 0,
                "vorgabe_ohne_daten": False,
                "mindest_hinweise": 1,
            }
        ],
        "hinweise": [
            {
                "id": "radar_belegt",
                "frage": "mensch_raum_a",
                "name": "Radar belegt",
                "quelle": "binary_sensor.radar_a",
                "bedingung": {"art": "zustand_ist", "wert": "on"},
                "punkte": 3,
            },
            {
                "id": "kamera_tier",
                "frage": "mensch_raum_a",
                "name": "Kamera sieht ein Tier",
                "quelle": "binary_sensor.kamera_a_tier",
                "bedingung": {"art": "zustand_ist", "wert": "on"},
                "punkte": -4,
            },
            {
                "id": "person_im_bett",
                "frage": "mensch_raum_a",
                "name": "Person im Bett",
                "quelle": "input_boolean.person_im_bett",
                "bedingung": {"art": "zustand_ist", "wert": "on", "seit_mindestens_s": 60},
                "punkte": -4,
            },
        ],
    }


@pytest.fixture
def setup(hass, hass_storage):
    """Regelwerk in den Speicher legen und HomeBrain einrichten."""

    async def _setup(regelwerk: dict[str, Any] | None = None) -> MockConfigEntry:
        hass_storage[STORE_KEY] = {
            "version": 1,
            "minor_version": 1,
            "key": STORE_KEY,
            "data": regelwerk if regelwerk is not None else beispiel_regelwerk(),
        }
        entry = MockConfigEntry(domain=DOMAIN, title="HomeBrain", data={})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return entry

    return _setup
