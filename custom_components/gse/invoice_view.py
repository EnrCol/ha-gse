"""Archived invoices for the card, only for signed-in users. The portal is never contacted from here."""

from aiohttp import web

from homeassistant.components.http import KEY_HASS, HomeAssistantView

from . import documents
from .archive import COST
from .const import DOMAIN
from .coordinator import async_folder
from .invoice_archive import InvoiceArchiveUnavailable


class GseInvoiceView(HomeAssistantView):
    """Serve the PDF of an invoice issued by the GSE."""

    url = "/api/gse/invoice/{number}"
    name = "api:gse:invoice"

    async def get(self, request: web.Request, number: str) -> web.StreamResponse:
        """Return the PDF, or why it cannot be opened."""
        hass = request.app[KEY_HASS]
        entries = hass.config_entries.async_loaded_entries(DOMAIN)
        invoices = entries[0].runtime_data.archive["invoices"] if entries else []
        relative = next((documents.invoice_name(item["number"], item["issued"]) for item in invoices
                         if item["kind"] == COST and item["number"] == number), None)
        if relative is None:
            return self.json_message("Fattura non trovata", 404)
        try:
            folder = await async_folder(hass)
            if not await hass.async_add_executor_job(folder.has, relative):
                return self.json_message("PDF non ancora archiviato", 404)
            path = await hass.async_add_executor_job(folder.path, relative)
        except (InvoiceArchiveUnavailable, OSError):
            return self.json_message("Archivio dei documenti non raggiungibile", 503)
        disposition = "attachment" if request.query.get("download") == "1" else "inline"
        return web.FileResponse(path, headers={
            "Content-Type": "application/pdf",
            "Content-Disposition": f'{disposition}; filename="{relative.rpartition("/")[2]}"',
            "Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer"})
