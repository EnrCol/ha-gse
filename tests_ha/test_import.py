"""Config flow, import command, sensors and persistence in a real Home Assistant core."""
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.components.frontend import DATA_PANELS
from homeassistant.setup import async_setup_component

from custom_components.gse.const import DOMAIN
from tests.test_archive import payload


@pytest.fixture
async def entry(hass, freezer: FrozenDateTimeFactory):
    freezer.move_to("2026-04-01T10:00:00+00:00")
    assert await async_setup_component(hass, "http", {})
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["type"] == "menu"
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": "manual"})
    await hass.async_block_till_done()
    assert result["type"] == "create_entry"
    return result["result"]


def value(hass, entry, key):
    from homeassistant.helpers import entity_registry as er
    return hass.states.get(er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}"))


async def test_import_sensors_and_restart(hass, entry, hass_ws_client, freezer):
    assert value(hass, entry, "last_payment").state == "unknown"
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "gse/import", "data": payload()})
    reply = await ws.receive_json()
    assert reply["result"]["added"] == 4 and reply["result"]["invoices"] == 5
    await hass.async_block_till_done()
    assert value(hass, entry, "last_payment").state == "60.0"
    assert value(hass, entry, "received_year").state == "80.00"
    assert value(hass, entry, "received_year").attributes["anni"]["2026"]["netto"] == 70.0
    assert value(hass, entry, "pending").state == "1045.50"
    assert float(value(hass, entry, "energy_year").state) == 1000.5

    await ws.send_json_auto_id({"type": "gse/import", "data": {"v": 1, "fatture": [], "mesi": []}})
    assert (await ws.receive_json())["error"]["code"] == "invalid_import"

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert value(hass, entry, "last_payment").state == "60.0"

    freezer.move_to("2026-04-30T12:00:00+00:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert value(hass, entry, "last_payment").state == "1040.0"
    assert value(hass, entry, "next_payment").state == "unknown"


async def test_only_admin_can_import(hass, entry, hass_ws_client, hass_read_only_access_token):
    ws = await hass_ws_client(hass, hass_read_only_access_token)
    await ws.send_json_auto_id({"type": "gse/import", "data": payload()})
    assert (await ws.receive_json())["error"]["code"] == "unauthorized"


async def test_panel_follows_entry_and_removal_deletes_archive(hass, entry, hass_ws_client, hass_storage):
    assert hass.data[DATA_PANELS]["gse-importa"].require_admin
    ws = await hass_ws_client(hass)
    await ws.send_json_auto_id({"type": "gse/import", "data": payload()})
    assert (await ws.receive_json())["success"]
    assert "gse.archive" in hass_storage
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "gse-importa" not in hass.data[DATA_PANELS]
    assert "gse.archive" not in hass_storage


async def test_single_entry(hass, entry):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert flow["reason"] == "single_instance_allowed"
