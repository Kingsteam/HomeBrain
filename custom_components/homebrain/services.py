"""Dienst homebrain.frage: Antwort, Sicherheit und Grund einer Frage."""

from __future__ import annotations

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
import voluptuous as vol

from .const import DOMAIN

SCHEMA_FRAGE = vol.Schema({vol.Required("frage"): cv.string})
SCHEMA_ORT = vol.Schema({vol.Required("ortsfrage"): cv.string, vol.Required("raum"): cv.string})


def async_setup_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, "frage"):
        return

    async def _frage(call: ServiceCall) -> ServiceResponse:
        from . import eintrag

        e = eintrag(hass)
        if e is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_geladen")
        antwort = e.runtime_data.kern.antwort(call.data["frage"])
        if antwort is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="frage_unbekannt",
                translation_placeholders={"frage": call.data["frage"]},
            )
        antwort.pop("hinweise", None)
        return antwort

    hass.services.async_register(
        DOMAIN, "frage", _frage, schema=SCHEMA_FRAGE, supports_response=SupportsResponse.ONLY
    )

    async def _ort_melden(call: ServiceCall) -> ServiceResponse:
        """Rückmeldung: „ist gerade in diesem Raum“ (zum Lernen und als starker Hinweis)."""
        from . import eintrag

        e = eintrag(hass)
        if e is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="nicht_geladen")
        merk = e.runtime_data.kern.melde_ort(call.data["ortsfrage"], call.data["raum"])
        if merk is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="ort_unbekannt",
                translation_placeholders={"ortsfrage": call.data["ortsfrage"], "raum": call.data["raum"]},
            )
        e.runtime_data.rueckmeldung_merken(merk)
        return merk

    hass.services.async_register(
        DOMAIN, "ort_melden", _ort_melden, schema=SCHEMA_ORT, supports_response=SupportsResponse.OPTIONAL
    )
