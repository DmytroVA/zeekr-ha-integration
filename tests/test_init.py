"""Setup, device, polling cadence, error tolerance, token persistence."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
import pytest

from custom_components.zeekr_cloud.api.errors import ZeekrAuthError, ZeekrHttpError
from custom_components.zeekr_cloud.const import CONF_ACCOUNT, DOMAIN

from .conftest import VIN, jwt, status_doc


async def _setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry.runtime_data.coordinators[VIN]


async def test_setup_creates_device_and_reads(hass, entry, cloud):
    coord = await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    dev = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, VIN)})
    assert (dev.name, dev.model, dev.model_id, dev.sw_version, dev.manufacturer) == (
        "Zeekr 001", "Zeekr 001", "DC1E-A2", "7.2.5e", "Zeekr")
    # first cycle: status + limits + schedule; no qrvs without a cable
    assert cloud.calls == ["status", "soc", "dsoc", "booking"]
    assert coord.data.soc == {"soc": "900"}
    assert coord.update_interval == timedelta(seconds=60)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_asleep_polls_every_5_min_and_skips_due_reads(hass, entry, cloud):
    cloud.status = status_doc(power_mode="1")
    coord = await _setup(hass, entry)
    assert coord.update_interval == timedelta(minutes=5)
    cloud.calls.clear()
    await coord.async_refresh()
    assert cloud.calls == ["status"]            # limits/booking not due yet
    # stale powerMode 0 (no upload for > 5 min) is asleep too
    cloud.status = status_doc(power_mode="0", age_s=600)
    await coord.async_refresh()
    assert coord.update_interval == timedelta(minutes=5)


async def test_qrvs_only_with_cable_or_v2l(hass, entry, cloud):
    cloud.status = status_doc(charger_conn="7")
    coord = await _setup(hass, entry)
    assert "qrvs" in cloud.calls and coord.data.qrvs["chargePower"] == "7.0"
    cloud.status = status_doc()
    cloud.calls.clear()
    await coord.async_refresh()
    assert cloud.calls == ["status"] and coord.data.qrvs is None
    coord.request_limits()
    cloud.calls.clear()
    await coord.async_refresh()
    assert cloud.calls == ["status", "soc", "dsoc"]


async def test_short_outage_keeps_data_then_unavailable(hass, entry, cloud):
    coord = await _setup(hass, entry)
    first = coord.data
    cloud.fail = ZeekrHttpError("boom")
    for _ in range(3):
        await coord.async_refresh()
    assert coord.last_update_success and coord.data is first and coord.fail_streak == 3
    coord.last_success = dt_util.utcnow() - timedelta(minutes=11)
    await coord.async_refresh()
    assert not coord.last_update_success
    cloud.fail = None
    await coord.async_refresh()
    assert coord.last_update_success and coord.fail_streak == 0


async def test_optional_read_failure_does_not_fail_cycle(hass, entry, cloud):
    cloud.codes["booking"] = "500000"
    coord = await _setup(hass, entry)
    assert coord.last_update_success and coord.data.booking is None


async def test_auth_failure_starts_reauth(hass, entry, cloud):
    coord = await _setup(hass, entry)
    cloud.fail = ZeekrAuthError("401", "HTTP 401", "/x")
    await coord.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert any(f["context"]["source"] == SOURCE_REAUTH for f in flows)


async def test_first_refresh_failure_is_not_ready(hass, entry, cloud):
    cloud.fail = ZeekrHttpError("down")
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_refreshed_tokens_are_saved_to_entry(hass, entry, cloud):
    coord = await _setup(hass, entry)
    new_access = jwt(dt_util.utcnow().timestamp() + 7 * 86400)

    async def refresh(self):
        self.account.tokens.access_token = new_access
        self.account.tokens.refresh_token = "RT2"
        self._persist()

    with patch("custom_components.zeekr_cloud.api.legacy.LegacyZeekrClient.refresh", refresh):
        await coord.client.refresh()
    tokens = entry.data[CONF_ACCOUNT]["tokens"]
    assert (tokens["access_token"], tokens["refresh_token"]) == (new_access, "RT2")
    assert entry.state is ConfigEntryState.LOADED      # token save does not reload


async def test_token_check_runs_once_a_day(hass, entry, cloud):
    calls = []

    async def ensure_fresh(self, min_ttl=86400):
        calls.append(min_ttl)
        return False

    with patch("custom_components.zeekr_cloud.api.legacy.LegacyZeekrClient.ensure_fresh",
               ensure_fresh):
        coord = await _setup(hass, entry)
        await coord.async_refresh()
    assert calls == [86400]


@pytest.mark.parametrize("research", ["off"])
async def test_mark_without_recording_raises(hass, entry, cloud, research):
    from homeassistant.exceptions import ServiceValidationError
    hass.config_entries.async_update_entry(entry, options={"research": research})
    await _setup(hass, entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "mark", {"text": "x"}, blocking=True)


async def test_two_cars_one_session(hass, cloud):
    """Two cars of one account: one client, two devices, two coordinators."""
    from pytest_homeassistant_custom_component.common import MockConfigEntry
    from custom_components.zeekr_cloud.const import CONF_VEHICLES
    from .conftest import account_data
    acc = account_data()
    acc["vehicles"].append({"vin": "LVVDB21B8MD999999", "model": "BX1E-A2"})
    e = MockConfigEntry(domain=DOMAIN, unique_id="k", data={
        CONF_ACCOUNT: acc, CONF_VEHICLES: {VIN: {"name": "Zeekr 001"},
                                           "LVVDB21B8MD999999": {"name": "Zeekr X"}}})
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    rt = e.runtime_data
    assert set(rt.coordinators) == {VIN, "LVVDB21B8MD999999"}
    assert len({id(c.client) for c in rt.coordinators.values()}) == 1
    devs = dr.async_entries_for_config_entry(dr.async_get(hass), e.entry_id)
    assert sorted((d.name, d.model) for d in devs) == [("Zeekr 001", "Zeekr 001"),
                                                       ("Zeekr X", "Zeekr X")]
    assert cloud.calls.count("status") == 2
