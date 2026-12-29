"""Archive and monthly reading of the GSE portal."""

import asyncio
from datetime import datetime, timedelta
import logging
from typing import Any

from aiohttp import CookieJar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import archive, portal
from .const import CONF_SAVED, DOMAIN, STORAGE_KEY, STORAGE_VERSION

_LOGGER = logging.getLogger(__name__)
FIRST_DAY = 2
RETRY = timedelta(days=1)
MAX_TRIES = 3
# After these the portal must not be tried again with the same credentials.
FINAL = (portal.LoginRefused, portal.PasswordExpired, portal.CodeRequired)
ISSUE = "automatic_failed"

type GseConfigEntry = ConfigEntry[GseCoordinator]


def archive_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Return the file that keeps the lists."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


async def with_portal[T](hass: HomeAssistant, action) -> T:
    """Run action on a portal with its own cookies; sign out and drop them at the end."""
    session = async_create_clientsession(hass, auto_cleanup=False, cookie_jar=CookieJar(quote_cookie=False))
    gse = portal.Portal(session)
    try:
        return await action(gse)
    finally:
        await gse.logout()
        session.detach()


class GseCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Hold the archive; every hour refresh what depends on the date and check if a reading is due."""

    config_entry: GseConfigEntry

    def __init__(self, hass: HomeAssistant, entry: GseConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(hours=1), always_update=False)
        self.store = archive_store(hass)
        self.archive = archive.empty()
        self._lock = asyncio.Lock()

    @property
    def automatic(self) -> bool:
        """Whether the credentials are saved."""
        return CONF_PASSWORD in self.config_entry.data

    async def _async_setup(self) -> None:
        self.archive = await self.store.async_load() or archive.empty()

    async def _async_update_data(self) -> dict[str, Any]:
        if self._due():
            self.config_entry.async_create_background_task(self.hass, self._async_monthly(), "gse_monthly")
        return self._summary()

    def _summary(self) -> dict[str, Any]:
        return archive.summarize(self.archive, dt_util.now().date())

    def _state(self) -> dict[str, Any]:
        """Progress of the monthly reading; new credentials start from scratch."""
        state = self.archive.get("auto") or {}
        saved = self.config_entry.data.get(CONF_SAVED)
        return state if state.get("saved") == saved else {"saved": saved}

    def _due(self) -> bool:
        if not self.automatic or self._lock.locked():
            return False
        state, now = self._state(), dt_util.now()
        if state.get("stopped") or state.get("month") == f"{now:%Y-%m}":
            return False
        if (after := state.get("after")) and now < datetime.fromisoformat(after):
            return False
        return "month" not in state or now.day >= FIRST_DAY

    async def _async_monthly(self) -> None:
        try:
            await self.async_read_portal()
        except (portal.PortalError, archive.InvalidImport):
            pass  # already logged and reported by async_read_portal

    async def async_read_portal(self) -> int:
        """Sign in, read the lists and import them; return how many invoices are new."""
        async with self._lock:
            state, data = self._state(), self.config_entry.data
            try:
                payload = await with_portal(self.hass, lambda gse: gse.read(
                    data[CONF_USERNAME], data[CONF_PASSWORD], dt_util.now().date()))
                added = await self.async_import(
                    payload, {"saved": state["saved"], "month": f"{dt_util.now():%Y-%m}"})
            except (portal.PortalError, archive.InvalidImport) as err:
                await self._async_failed(state, err)
                raise
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE)
            _LOGGER.info("Lettura dal portale GSE riuscita: %s fatture nuove", added)
            return added

    async def _async_failed(self, state: dict[str, Any], err: Exception) -> None:
        """Remember the failure, so a restart does not try again too soon."""
        _LOGGER.warning("Lettura dal portale GSE non riuscita (%s): %s", err, " > ".join(getattr(err, "steps", [])))
        state = dict(state)
        if isinstance(err, FINAL):
            state["stopped"] = str(err)
        else:
            state["tries"] = state.get("tries", 0) + 1
            state["after"] = (dt_util.now() + RETRY).isoformat()
            if state["tries"] >= MAX_TRIES:
                state.update(tries=0, month=f"{dt_util.now():%Y-%m}")
                self._report("portal")
        self.archive = {**self.archive, "auto": state}
        await self.store.async_save(self.archive)
        self.async_report_stop()

    @callback
    def async_report_stop(self) -> None:
        """Ask for what only the user can fix; called again at every start."""
        if not self.automatic or not (stopped := self._state().get("stopped")):
            return
        if stopped == portal.CodeRequired.key:
            self._report("code")
        else:
            self.config_entry.async_start_reauth(self.hass)

    def _report(self, reason: str) -> None:
        ir.async_create_issue(
            self.hass, DOMAIN, ISSUE, is_fixable=False, is_persistent=False,
            severity=ir.IssueSeverity.WARNING, translation_key=f"{ISSUE}_{reason}",
        )

    async def async_import(self, payload: Any, auto: dict[str, Any] | None = None) -> int:
        """Save a full copy of the portal lists and return how many invoices are new."""
        merged, added = archive.merge(self.archive, archive.parse(payload), dt_util.utcnow().isoformat())
        if auto or self.archive.get("auto"):
            merged["auto"] = auto or self.archive["auto"]
        await self.store.async_save(merged)
        self.archive = merged
        self.async_set_updated_data(self._summary())
        return added
