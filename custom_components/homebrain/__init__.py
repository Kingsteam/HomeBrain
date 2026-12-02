"""HomeBrain: ein Weltmodell des Hauses für Home Assistant.

Beantwortet Fragen wie „Ist jemand im Wohnzimmer?“ mit Ja/Nein, Sicherheit
und Grund. Schaltet selbst nichts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN,
    MAX_PRUEFPUNKTE,
    MAX_RUECKMELDUNGEN,
    STORE_KEY,
    STORE_KEY_EINSTELLUNGEN,
    STORE_KEY_KI_DIENSTE,
    STORE_KEY_PRUEFPUNKTE,
    STORE_KEY_RUECKMELDUNGEN,
    STORE_KEY_VERLAUF,
    STORE_VERSION,
)
from .core import HomeBrainKern
from .melder import Melder
from .panel import async_panel_anmelden, panel_abmelden
from .regelwerk import Regelwerk
from .services import async_setup_services
from .websocket import async_setup_websocket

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
    kern.async_start()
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
    entry.runtime_data = daten
    async_setup_services(hass)
    async_setup_websocket(hass)
    await async_panel_anmelden(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomeBrainConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        entry.runtime_data.kern.async_stop()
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
