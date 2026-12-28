"""Config flow: a single confirmation, no credentials."""

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class GseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create the only GSE entry."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Confirm; data arrives later from the import page."""
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="GSE Ritiro Dedicato", data={})
