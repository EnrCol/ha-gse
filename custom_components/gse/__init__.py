"""Import GSE Ritiro Dedicato settlement reports."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import DOMAIN, REPORTS
from .rid import summarize

type GseConfigEntry = ConfigEntry[DataUpdateCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: GseConfigEntry) -> bool:
    """Load the imported archive."""

    async def read_archive():
        return summarize(entry.data[REPORTS])

    coordinator = DataUpdateCoordinator(
        hass, logging.getLogger(__name__), config_entry=entry,
        name=DOMAIN, update_method=read_archive, always_update=False,
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GseConfigEntry) -> bool:
    """Unload the imported archive."""
    return await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR])
