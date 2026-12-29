"""Archive of the documents, card data and PDF view in a real Home Assistant core."""
import json
from pathlib import Path

import pytest

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir

from custom_components.gse.const import DOMAIN
from tests.test_archive import payload
from tests_ha.test_automatic import entry, gse, tick  # noqa: F401

FILES = 51


@pytest.fixture
def nas(hass, tmp_path, monkeypatch):
    """A NAS share configured as for the other utilities, connected or not."""
    root = tmp_path / "share/HABolletteGSE"
    root.mkdir(parents=True)
    marker = root / ".ha-invoice-archive"
    marker.write_text("gse")
    monkeypatch.setattr("custom_components.gse.invoice_archive._SHARE", tmp_path / "share")
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "archivio_bollette.json").write_text(json.dumps({"gse": {"root": str(root)}}))
    return marker


async def download(hass):
    return await hass.services.async_call(DOMAIN, "download_invoices", {}, blocking=True, return_response=True)


def documents(hass):
    return hass.states.get("sensor.gse_last_import").attributes["documenti"]


async def test_monthly_reading_archives_on_the_nas(hass, nas, entry, gse, freezer, hass_client, hass_ws_client):  # noqa: F811
    assert documents(hass) == {"archiviati": FILES, "nuovi": FILES, "non_scaricati": 0, "archivio_disponibile": True}
    assert (nas.parent / "2026/2026-01-20-fattura-gse-202601.pdf").is_file()
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "gse/history"})
    history = (await ws.receive_json())["result"]
    assert history["archivio"] and [i["numero"] for i in history["fatture"] if i["pdf"]] == ["202601", "202501"]

    client = await hass_client()
    reply = await client.get("/api/gse/invoice/202601")
    assert reply.status == 200 and await reply.read() == b"%PDF-1.4 202601"
    assert reply.headers["Content-Disposition"] == 'inline; filename="2026-01-20-fattura-gse-202601.pdf"'
    assert (await client.get("/api/gse/invoice/202612R")).status == 404
    nas.unlink()
    assert (await client.get("/api/gse/invoice/202601")).status == 503
    nas.write_text("gse")

    await tick(hass, freezer, "2027-01-02T12:00:00+00:00")
    assert documents(hass)["nuovi"] == 0 and gse.sessions[-1].files == []


async def test_pdf_needs_sign_in(hass, nas, entry, hass_client_no_auth):  # noqa: F811
    assert (await (await hass_client_no_auth()).get("/api/gse/invoice/202601")).status == 401


async def test_nas_disconnected_keeps_the_data(hass, nas, entry, gse, freezer):  # noqa: F811
    nas.unlink()
    await tick(hass, freezer, "2027-01-02T12:00:00+00:00")
    assert entry.runtime_data.archive["auto"]["month"] == "2027-01"
    assert not documents(hass)["archivio_disponibile"]
    assert ir.async_get(hass).async_get_issue(DOMAIN, "archive_failed").translation_key == "archive_failed_unavailable"
    with pytest.raises(HomeAssistantError):
        await download(hass)
    nas.write_text("gse")
    assert await download(hass) == {"saved": 0, "present": FILES, "failed": 0}
    assert ir.async_get(hass).async_get_issue(DOMAIN, "archive_failed") is None


async def test_portal_without_files(hass, entry, gse, nas):  # noqa: F811
    gse.mode = "senza_file"
    with pytest.raises(HomeAssistantError):
        await download(hass)
    assert documents(hass)["non_scaricati"] == FILES and len(gse.sessions[-1].files) == 3
    assert len(entry.runtime_data.archive["invoices"]) == 24
    gse.mode = ""
    assert (await download(hass))["saved"] == FILES


async def test_without_nas_only_on_request(hass, entry, gse, tmp_path):  # noqa: F811
    assert documents(hass) is None and gse.sessions[-1].files == []
    hass.config.media_dirs = {"local": str(tmp_path)}
    assert (await download(hass))["saved"] == FILES
    assert (Path(tmp_path) / "gse/ritiro_dedicato/elenco-fatture-e-pagamenti.csv").is_file()


async def test_card_and_manual_import(hass, nas, entry, gse, hass_ws_client):  # noqa: F811
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "lovelace/resources"})
    urls = [item["url"] for item in (await ws.receive_json())["result"]]
    assert len(urls) == 1 and urls[0].startswith("/gse_card/gse-history-card.js?v=")
    await ws.send_json_auto_id({"type": "gse/import", "data": payload()})
    assert (await ws.receive_json())["success"]
    assert documents(hass)["archiviati"] == FILES
    assert len((nas.parent / "elenco-fatture-e-pagamenti.csv").read_text("utf-8-sig").splitlines()) > 25
    assert await hass.config_entries.async_remove(entry.entry_id)
    await ws.send_json_auto_id({"type": "lovelace/resources"})
    assert (await ws.receive_json())["result"] == []
    assert (nas.parent / "2026/2026-01-20-fattura-gse-202601.pdf").is_file()
