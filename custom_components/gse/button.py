"""Button that reads the portal now, only when the credentials are saved."""

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import archive, portal
from .const import DOMAIN
from .coordinator import GseConfigEntry


async def async_setup_entry(
    hass: HomeAssistant, entry: GseConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the button."""
    if entry.runtime_data.automatic:
        async_add_entities([GseReadButton(entry)])


class GseReadButton(ButtonEntity):
    """Sign in and import without waiting for the next month."""

    _attr_has_entity_name = True
    _attr_translation_key = "read_now"
    _attr_icon = "mdi:cloud-download"

    def __init__(self, entry: GseConfigEntry) -> None:
        self._coordinator = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}_read_now"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)})

    async def async_press(self) -> None:
        """Read the portal."""
        try:
            await self._coordinator.async_read_portal()
        except portal.PortalError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=err.key) from None
        except archive.InvalidImport:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="portal_changed") from None
