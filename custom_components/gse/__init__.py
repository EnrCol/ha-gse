"""GSE Ritiro Dedicato: payments and energy, read every month or imported with a bookmarklet."""

from pathlib import Path
from typing import Any

import probatio as pr

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.frontend import async_remove_panel
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import archive
from .card_resource import async_register_card, async_unregister_card
from .const import CARD_PATH, DOMAIN, PANEL_PATH, PDFJS_PATH, SERVICE_DOWNLOAD, STATIC_PATH
from .coordinator import ARCHIVE_ISSUE, ISSUE, GseConfigEntry, GseCoordinator, archive_store
from .invoice_view import GseInvoiceView

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = [Platform.BUTTON, Platform.SENSOR]
WWW = Path(__file__).with_name("www")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve the panel files and register the import command."""
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_PATH, str(WWW), False)])
    await async_register_card(hass, CARD_PATH, WWW / "gse-history-card.js", PDFJS_PATH)
    websocket_api.async_register_command(hass, ws_import)
    websocket_api.async_register_command(hass, ws_history)
    hass.http.register_view(GseInvoiceView)

    async def download(call: ServiceCall) -> ServiceResponse:
        """Read the portal now and archive the missing documents."""
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        if not entries or not (coordinator := entries[0].runtime_data).automatic:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_credentials")
        await coordinator.async_read_now(download=True)
        result = coordinator.archive["documents"]
        if result["error"] or result["failed"]:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="archive_unavailable" if result["error"] else "documents_failed",
                translation_placeholders={"failed": str(result["failed"])})
        return {key: result[key] for key in ("saved", "present", "failed")}

    hass.services.async_register(
        DOMAIN, SERVICE_DOWNLOAD, download, schema=pr.Schema({}), supports_response=SupportsResponse.OPTIONAL)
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
    """Delete the data, which can be imported again. The archived documents stay where they are."""
    ir.async_delete_issue(hass, DOMAIN, ISSUE)
    ir.async_delete_issue(hass, DOMAIN, ARCHIVE_ISSUE)
    await archive_store(hass).async_remove()
    await async_unregister_card(hass, CARD_PATH)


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
    await entries[0].runtime_data.async_archive()
    data = entries[0].runtime_data.data
    connection.send_result(msg["id"], {"added": added, "invoices": data["invoices"], "last": data["last"]})


@websocket_api.websocket_command({pr.Required("type"): "gse/history"})
@websocket_api.async_response
async def ws_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any],
) -> None:
    """Give the card the whole history, which is too long for the attributes of a sensor."""
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "Integrazione GSE non attiva")
        return
    connection.send_result(msg["id"], await entries[0].runtime_data.async_history())
