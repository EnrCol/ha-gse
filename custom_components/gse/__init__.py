"""GSE Ritiro Dedicato: payments and energy, read every month or imported with a bookmarklet."""

from pathlib import Path
from typing import Any

import probatio as pr

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import archive
from .const import DOMAIN, PANEL_PATH, STATIC_PATH
from .coordinator import ISSUE, GseConfigEntry, GseCoordinator, archive_store

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.SENSOR]
WWW = Path(__file__).with_name("www")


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
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
    coordinator.async_report_stop()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass, frontend_url_path=PANEL_PATH, webcomponent_name="gse-import-panel",
        module_url=f"{STATIC_PATH}/panel.js?v={version}", require_admin=True, config_panel_domain=DOMAIN,
        config={"bookmarklet": f"{STATIC_PATH}/bookmarklet.js?v={version}", "path": f"/{PANEL_PATH}"},
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GseConfigEntry) -> bool:
    """Unload the sensors and remove the import page."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        async_remove_panel(hass, PANEL_PATH)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: GseConfigEntry) -> None:
    """Delete the archive: the portal lists can be imported again."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
    await archive_store(hass).async_remove()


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
