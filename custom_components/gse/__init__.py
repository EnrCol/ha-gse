"""GSE Ritiro Dedicato: payments and energy imported from the browser with a bookmarklet."""

from datetime import timedelta
import logging
from pathlib import Path
from typing import Any

import probatio as pr

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from . import archive
from .const import DOMAIN, PANEL_PATH, STATIC_PATH, STORAGE_KEY, STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
WWW = Path(__file__).with_name("www")

type GseConfigEntry = ConfigEntry[GseCoordinator]


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


class GseCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Hold the archive; the hourly refresh only moves expected payments to received."""

    def __init__(self, hass: HomeAssistant, entry: GseConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(hours=1), always_update=False)
        self.store = _store(hass)
        self.archive = archive.empty()

    async def _async_setup(self) -> None:
        self.archive = await self.store.async_load() or archive.empty()

    async def _async_update_data(self) -> dict[str, Any]:
        return archive.summarize(self.archive, dt_util.now().date())

    async def async_import(self, payload: Any) -> int:
        """Save a full copy of the portal lists and return how many invoices are new."""
        merged, added = archive.merge(self.archive, archive.parse(payload), dt_util.utcnow().isoformat())
        await self.store.async_save(merged)
        self.archive = merged
        self.async_set_updated_data(archive.summarize(merged, dt_util.now().date()))
        return added


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the panel files and register the import command."""
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_PATH, str(WWW), False)])
    websocket_api.async_register_command(hass, ws_import)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GseConfigEntry) -> bool:
    """Load the archive, the sensors and the import page."""
    coordinator = GseCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, [Platform.SENSOR])
    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL_PATH, webcomponent_name="gse-import-panel",
        module_url=f"{STATIC_PATH}/panel.js?v={version}", require_admin=True, config_panel_domain=DOMAIN,
        config={"bookmarklet": f"{STATIC_PATH}/bookmarklet.js?v={version}", "path": f"/{PANEL_PATH}"},
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GseConfigEntry) -> bool:
    """Unload the sensors and remove the import page."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, [Platform.SENSOR]):
        async_remove_panel(hass, PANEL_PATH)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: GseConfigEntry) -> None:
    """Delete the archive: the portal lists can be imported again."""
    await _store(hass).async_remove()


@websocket_api.require_admin
@websocket_api.websocket_command({pr.Required("type"): "gse/import", pr.Required("data"): dict})
@websocket_api.async_response
async def ws_import(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any],
) -> None:
    """Import the lists confirmed by an administrator on the panel."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Integrazione GSE non attiva")
        return
    try:
        added = await entries[0].runtime_data.async_import(msg["data"])
    except archive.InvalidImport as err:
        connection.send_error(msg["id"], "invalid_import", str(err))
        return
    data = entries[0].runtime_data.data
    connection.send_result(msg["id"], {"added": added, "invoices": data["invoices"], "last": data["last"]})
