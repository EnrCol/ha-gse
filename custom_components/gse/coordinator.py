"""Archive and monthly reading of the GSE portal."""

import asyncio
from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import Any

from aiohttp import CookieJar

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import archive, documents, portal
from .const import CONF_SAVED, DOMAIN, STORAGE_KEY, STORAGE_VERSION
from .invoice_archive import InvoiceArchiveUnavailable, load_invoice_archive

_LOGGER = logging.getLogger(__name__)
FIRST_DAY = 2
RETRY = timedelta(days=1)
MAX_TRIES = 3
# After these the portal must not be tried again with the same credentials.
FINAL = (portal.LoginRefused, portal.PasswordExpired, portal.CodeRequired)
ISSUE = "automatic_failed"
ARCHIVE_ISSUE = "archive_failed"
MAX_FAILED = 3

type GseConfigEntry = ConfigEntry[GseCoordinator]


def archive_store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    """Return the file that keeps the lists."""
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


async def async_folder(hass: HomeAssistant) -> documents.Folder:
    """Return the archive folder; raise when the configured NAS is not available."""
    nas = await hass.async_add_executor_job(
        load_invoice_archive, Path(hass.config.path("archivio_bollette.json")), DOMAIN)
    media = hass.config.media_dirs.get("local") or hass.config.path("media")
    return documents.Folder(Path(media) / DOMAIN / "ritiro_dedicato", nas)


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

    async def async_read_portal(self, download: bool = False) -> int:
        """Sign in, read the lists and import them; return how many invoices are new.

        The documents follow in the same session: always with an archive on the NAS, otherwise only on request.
        """
        async with self._lock:
            state, data = self._state(), self.config_entry.data
            try:
                async def read(gse: portal.Portal) -> int:
                    payload = await gse.read(data[CONF_USERNAME], data[CONF_PASSWORD], dt_util.now().date())
                    added = await self.async_import(
                        payload, {"saved": state["saved"], "month": f"{dt_util.now():%Y-%m}"})
                    await self.async_archive(gse, download)
                    return added

                added = await with_portal(self.hass, read)
            except (portal.PortalError, archive.InvalidImport) as err:
                await self._async_failed(state, err)
                raise
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE)
            _LOGGER.info("Lettura dal portale GSE riuscita: %s fatture nuove", added)
            return added

    async def async_read_now(self, download: bool = False) -> None:
        """Read the portal for a button or an action, with an error the user can understand."""
        try:
            await self.async_read_portal(download)
        except portal.PortalError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key=err.key) from None
        except archive.InvalidImport:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="portal_changed") from None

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

    def _report(self, reason: str, issue: str = ISSUE) -> None:
        ir.async_create_issue(
            self.hass, DOMAIN, issue, is_fixable=False, is_persistent=False,
            severity=ir.IssueSeverity.WARNING, translation_key=f"{issue}_{reason}",
        )

    async def async_archive(self, gse: portal.Portal | None = None, download: bool = False) -> None:
        """Archive the missing documents and the lists. The data are already saved: a failure is only reported."""
        result = {"when": dt_util.utcnow().isoformat(), "saved": 0, "present": 0, "failed": 0, "error": None}
        run = self.hass.async_add_executor_job
        try:
            folder = await async_folder(self.hass)
            if folder.nas is None and not download:
                return
            wanted, result["present"] = await run(documents.missing, folder, gse.documents if gse else [])
            in_a_row = 0
            for n, document in enumerate(wanted):
                try:
                    name, content = await gse.download(document)
                    result["saved" if await run(documents.store, folder, document, name, content) else "present"] += 1
                    in_a_row = 0
                except (portal.PortalError, ValueError) as err:
                    _LOGGER.warning("Documento GSE non scaricato (%s): %s", document.kind, (
                        gse.steps[-1] if isinstance(err, portal.PortalError) else err))
                    in_a_row += 1
                    result["failed"] += 1
                    if in_a_row == MAX_FAILED:
                        result["failed"] += len(wanted) - n - 1
                        break
            await run(documents.store_lists, folder, self.archive)
        except (InvoiceArchiveUnavailable, OSError) as err:
            _LOGGER.warning("Archivio dei documenti GSE non disponibile: %s", type(err).__name__)
            result["error"] = "unavailable"
        if gse is None:  # only the lists: keep the count of the last reading
            result = {**(self.archive.get("documents") or result), "error": result["error"]}
        self.archive = {**self.archive, "documents": result}
        await self.store.async_save(self.archive)
        self.async_set_updated_data(self._summary())
        if result["error"] or result["failed"]:
            self._report("unavailable" if result["error"] else "documents", ARCHIVE_ISSUE)
        else:
            ir.async_delete_issue(self.hass, DOMAIN, ARCHIVE_ISSUE)

    async def async_history(self) -> dict[str, Any]:
        """Return the whole archive for the card, telling which PDFs can be opened."""
        data = archive.history(self.archive, dt_util.now().date())

        def mark(folder: documents.Folder) -> None:
            for item in data["fatture"]:
                item["pdf"] = item["tipo"] == archive.COST and folder.has(
                    documents.invoice_name(item["numero"], item["emissione"]))

        try:
            await self.hass.async_add_executor_job(mark, await async_folder(self.hass))
            data["archivio"] = True
        except (InvoiceArchiveUnavailable, OSError):
            data["archivio"] = False
        return data

    async def async_import(self, payload: Any, auto: dict[str, Any] | None = None) -> int:
        """Save a full copy of the portal lists and return how many invoices are new."""
        merged, added = archive.merge(self.archive, archive.parse(payload), dt_util.utcnow().isoformat())
        if auto or self.archive.get("auto"):
            merged["auto"] = auto or self.archive["auto"]
        if self.archive.get("documents"):
            merged["documents"] = self.archive["documents"]
        await self.store.async_save(merged)
        self.archive = merged
        self.async_set_updated_data(self._summary())
        return added
