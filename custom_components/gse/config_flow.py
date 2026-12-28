"""Config flow: monthly reading with saved credentials, or only the bookmark."""

from collections.abc import Mapping
import logging
from typing import Any

import probatio as pr

from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from homeassistant.util import dt as dt_util

from .const import CONF_SAVED, DOMAIN
from .coordinator import with_portal
from .portal import Portal, PortalError

_LOGGER = logging.getLogger(__name__)
SCHEMA = pr.Schema({
    pr.Required(CONF_USERNAME): TextSelector(TextSelectorConfig(autocomplete="username")),
    pr.Required(CONF_PASSWORD): TextSelector(
        TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")),
})


class GseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Create or change the only GSE entry."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose how the data arrives."""
        return self.async_show_menu(step_id="user", menu_options=["automatic", "manual"])

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add, change or remove the credentials."""
        return self.async_show_menu(step_id="reconfigure", menu_options=["automatic", "manual"])

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The portal refused the saved credentials."""
        return await self.async_step_automatic()

    async def async_step_automatic(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Try the credentials once and save them only if the portal opens."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username, password = user_input[CONF_USERNAME].strip(), user_input[CONF_PASSWORD]

            async def check(gse: Portal) -> None:
                await gse.login(username, password)
                await gse.open_rid()

            try:
                await with_portal(self.hass, check)
            except PortalError as err:
                _LOGGER.warning("Accesso al portale GSE non riuscito (%s): %s", err, " > ".join(err.steps))
                errors["base"] = err.key
            else:
                return self._save({
                    CONF_USERNAME: username, CONF_PASSWORD: password, CONF_SAVED: dt_util.utcnow().isoformat()})
        schema = self.add_suggested_values_to_schema(SCHEMA, {CONF_USERNAME: (user_input or {}).get(CONF_USERNAME, "")})
        return self.async_show_form(step_id="automatic", data_schema=schema, errors=errors)

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Only the bookmark; saved credentials are deleted."""
        return self._save({})

    def _save(self, data: dict[str, Any]) -> ConfigFlowResult:
        if self.source == SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data=data)
        return self.async_create_entry(title="GSE Ritiro Dedicato", data=data)
