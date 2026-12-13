"""Configuration flow for importing GSE RID settlement CSVs."""

from homeassistant.components.file_upload import process_uploaded_file
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import FileSelector, FileSelectorConfig
import probatio as pr

from .const import CSV_FILE, DOMAIN, REPORTS
from .rid import (
    MAX_BYTES,
    InvalidReportFilename,
    Report,
    ReportConflict,
    merge_reports,
    parse_report,
)

SCHEMA = pr.Schema({
    pr.Required(CSV_FILE): FileSelector(FileSelectorConfig(accept=".csv")),
})


def _read_upload(hass: HomeAssistant, file_id: str) -> list[Report]:
    """Consume the temporary upload on the executor."""
    with process_uploaded_file(hass, file_id) as path, path.open("rb") as stream:
        return parse_report(stream.read(MAX_BYTES + 1), filename=path.name)


class GseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up or add a report to the local GSE archive."""

    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        """Create a single archive."""
        await self.async_set_unique_id("rid_csv")
        self._abort_if_unique_id_configured()
        return await self._async_import("user", user_input)

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        """Add a report to the existing archive."""
        return await self._async_import("reconfigure", user_input)

    async def _async_import(self, step_id, user_input) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            try:
                reports = await self.hass.async_add_executor_job(
                    _read_upload, self.hass, user_input[CSV_FILE]
                )
            except InvalidReportFilename:
                errors["base"] = "invalid_filename"
            except (OSError, ValueError):
                errors["base"] = "invalid_csv"
            else:
                if step_id == "user":
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title="GSE Ritiro Dedicato", data={REPORTS: reports}
                    )
                entry = self._get_reconfigure_entry()
                try:
                    combined = merge_reports(entry.data[REPORTS], reports)
                except ReportConflict:
                    errors["base"] = "report_conflict"
                else:
                    return self.async_update_reload_and_abort(
                        entry, data_updates={REPORTS: combined}
                    )
        return self.async_show_form(step_id=step_id, data_schema=SCHEMA, errors=errors)
