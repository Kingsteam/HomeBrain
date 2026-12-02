"""Das Panel „HomeBrain“ in der Seitenleiste anmelden."""

from __future__ import annotations

import hashlib
from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN

PFAD = Path(__file__).parent / "frontend"
URL = f"/{DOMAIN}_frontend"
DATEI = "homebrain-panel.js"
_ANGEMELDET = f"{DOMAIN}_panel"


def _pruefsumme() -> str:
    return hashlib.sha256((PFAD / DATEI).read_bytes()).hexdigest()[:12]


async def async_panel_anmelden(hass: HomeAssistant) -> None:
    """Einmal je Start. Bleibt beim Neuladen des Eintrags stehen, damit die Seite nicht wegspringt."""
    if hass.data.get(_ANGEMELDET):
        return
    hass.data[_ANGEMELDET] = True
    await hass.http.async_register_static_paths([StaticPathConfig(URL, str(PFAD), False)])
    version = await hass.async_add_executor_job(_pruefsumme)
    await panel_custom.async_register_panel(
        hass,
        webcomponent_name="homebrain-panel",
        frontend_url_path=DOMAIN,
        module_url=f"{URL}/{DATEI}?v={version}",
        sidebar_title="HomeBrain",
        sidebar_icon="mdi:brain",
        require_admin=True,
        config={},
    )


def panel_abmelden(hass: HomeAssistant) -> None:
    from homeassistant.components import frontend

    if hass.data.pop(_ANGEMELDET, None):
        frontend.async_remove_panel(hass, DOMAIN)
