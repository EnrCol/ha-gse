"""Saved credentials: first reading, monthly schedule, refusals and button."""
from datetime import timedelta
import logging
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er, issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.gse.const import DOMAIN
from tests.fake_portal import FakePortal

GOOD = {"username": "RSSMRA00A00A000A", "password": "giusta"}


@pytest.fixture
def gse():
    """Each sign-in gets a new session; the fixture keeps them and the mode to use."""
    class Site:
        mode, sessions = "", []

        def open(self, *args, **kwargs):
            self.sessions.append(FakePortal(self.mode))
            return self.sessions[-1]

        @property
        def logins(self):
            return sum(session.logins for session in self.sessions)

    site = Site()
    site.sessions = []
    with patch("custom_components.gse.coordinator.async_create_clientsession", site.open):
        yield site


async def tick(hass, freezer, when):
    freezer.move_to(when)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def start(hass, step=None):
    flow = await hass.config_entries.flow.async_init(DOMAIN, context=step or {"source": "user"})
    return await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": "automatic"})


@pytest.fixture
async def entry(hass, freezer, gse):
    freezer.move_to("2026-12-29T10:00:00+00:00")
    assert await async_setup_component(hass, "http", {})
    flow = await start(hass)
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], GOOD)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["type"] == "create_entry"
    return result["result"]


async def test_first_reading_then_once_a_month(hass, entry, gse, freezer, hass_storage, caplog):
    caplog.set_level(logging.DEBUG)
    archive = entry.runtime_data.archive
    assert (len(archive["invoices"]), len(archive["months"]), gse.logins) == (24, 48, 2)
    await tick(hass, freezer, "2026-12-31T12:00:00+00:00")
    await tick(hass, freezer, "2027-01-01T12:00:00+00:00")
    assert gse.logins == 2
    await tick(hass, freezer, "2027-01-02T12:00:00+00:00")
    assert gse.logins == 3
    await tick(hass, freezer, "2027-01-20T12:00:00+00:00")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert gse.logins == 3
    told = caplog.text + str(hass_storage["gse.archive"]) + str(hass.states.async_all())
    assert "giusta" not in told and GOOD["username"] not in told and "SEGRETO" not in told


async def test_wrong_credentials_are_not_saved(hass, gse, freezer):
    assert await async_setup_component(hass, "http", {})
    flow = await start(hass)
    for mode, password, error in (("", "errata", "invalid_auth"), ("codice", "giusta", "code_required"),
                                  ("giu", "giusta", "cannot_connect")):
        gse.mode = mode
        flow = await hass.config_entries.flow.async_configure(flow["flow_id"], {**GOOD, "password": password})
        assert flow["errors"] == {"base": error}
    assert not hass.config_entries.async_entries(DOMAIN)


async def test_code_stops_until_new_credentials(hass, entry, gse, freezer):
    gse.mode = "codice"
    await tick(hass, freezer, "2027-01-05T12:00:00+00:00")
    logins = gse.logins
    assert ir.async_get(hass).async_get_issue(DOMAIN, "automatic_failed").translation_key == "automatic_failed_code"
    for day in ("2027-01-07", "2027-02-05"):
        await tick(hass, freezer, f"{day}T12:00:00+00:00")
    assert gse.logins == logins and len(entry.runtime_data.archive["invoices"]) == 24
    gse.mode = ""
    flow = await start(hass, {"source": "reconfigure", "entry_id": entry.entry_id})
    result = await hass.config_entries.flow.async_configure(flow["flow_id"], GOOD)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["reason"] == "reconfigure_successful" and gse.logins == logins + 2
    assert ir.async_get(hass).async_get_issue(DOMAIN, "automatic_failed") is None


async def test_refused_password_asks_once(hass, entry, gse, freezer):
    hass.config_entries.async_update_entry(entry, data={**entry.data, "password": "errata"})
    await tick(hass, freezer, "2027-01-05T12:00:00+00:00")
    logins = gse.logins
    await tick(hass, freezer, "2027-01-08T12:00:00+00:00")
    assert gse.logins == logins
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]
    result = await hass.config_entries.flow.async_configure(flows[0]["flow_id"], GOOD)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["reason"] == "reauth_successful" and entry.data["password"] == "giusta"


async def test_portal_down_retries_daily_then_next_month(hass, entry, gse, freezer):
    gse.mode = "giu"
    count = len(gse.sessions)
    for hours in range(0, 24 * 10, 6):
        freezer.move_to("2027-01-05T12:00:00+00:00")
        freezer.tick(timedelta(hours=hours))
        async_fire_time_changed(hass)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(gse.sessions) - count == 3
    assert ir.async_get(hass).async_get_issue(DOMAIN, "automatic_failed").translation_key == "automatic_failed_portal"
    gse.mode = ""
    await tick(hass, freezer, "2027-02-02T12:00:00+00:00")
    assert ir.async_get(hass).async_get_issue(DOMAIN, "automatic_failed") is None


async def test_button_and_removing_credentials(hass, entry, gse):
    button = er.async_get(hass).async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_read_now")
    logins = gse.logins
    await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    assert gse.logins == logins + 1
    gse.mode = "scaduta"
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("button", "press", {"entity_id": button}, blocking=True)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id})
    await hass.config_entries.flow.async_configure(flow["flow_id"], {"next_step_id": "manual"})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert dict(entry.data) == {} and len(entry.runtime_data.archive["invoices"]) == 24
    assert hass.states.get(button).state == "unavailable"
