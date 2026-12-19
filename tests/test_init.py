"""Tests for pyscript config flow."""

import logging
from datetime import timedelta
from unittest import mock

from aiohttp import ClientConnectionError
from homeassistant import data_entry_flow
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from myPyllant.api import MyPyllantAPI
from myPyllant.http_client import AuthenticationFailed
from myPyllant.tests.generate_test_data import DATA_DIR
from myPyllant.tests.utils import load_test_data

from custom_components.mypyllant.const import (
    DOMAIN,
    OPTION_REFRESH_ENERGY_NIGHTLY,
    OPTION_UPDATE_INTERVAL_DAILY,
)
from custom_components.mypyllant import (
    async_remove_config_entry_device,
    async_setup_entry,
)
from custom_components.mypyllant.config_flow import DATA_SCHEMA
from tests.utils import get_config_entry, test_user_input

_LOGGER = logging.getLogger(__name__)


async def test_flow_init(hass):
    """Test the initial flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    expected = {
        "data_schema": DATA_SCHEMA,
        "description_placeholders": None,
        "errors": {},
        "flow_id": mock.ANY,
        "handler": "mypyllant",
        "step_id": "user",
        "type": "form",
        "last_step": None,
        "preview": None,
    }
    assert expected == result


async def test_user_flow_minimum_fields(hass: HomeAssistant):
    """Test user config flow with minimum fields."""
    # test form shows
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["step_id"] == "user"

    with mock.patch(
        "custom_components.mypyllant.config_flow.validate_input",
        side_effect=AuthenticationFailed,
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input=test_user_input,
        )

    assert result["type"] == data_entry_flow.FlowResultType.FORM


async def test_async_setup(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
):
    test_data = load_test_data(DATA_DIR / "heatpump_heat_curve")
    with mypyllant_aioresponses(test_data) as _:
        config_entry = get_config_entry()
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

        mock.patch("myPyllant.api.MyPyllantAPI", mocked_api)
        result = await async_setup_entry(hass, config_entry)
        assert result, "Component did not setup successfully"

        result = await hass.config_entries.async_unload(config_entry.entry_id)
        assert result, "Component did not unload successfully"

    await mocked_api.aiohttp_session.close()


async def test_async_setup_network_error_retries(hass: HomeAssistant):
    """A network error during login (e.g. DNS not ready at boot) must lead to setup_retry, not setup_error"""
    config_entry = get_config_entry()
    config_entry.add_to_hass(hass)
    with mock.patch(
        "custom_components.mypyllant.MyPyllantAPI.login",
        side_effect=ClientConnectionError("DNS server returned general failure"),
    ):
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize(
    "options,refreshed",
    [
        ({}, False),
        ({OPTION_REFRESH_ENERGY_NIGHTLY: True}, True),
        ({OPTION_REFRESH_ENERGY_NIGHTLY: False}, False),
    ],
)
async def test_daily_data_refreshed_at_night(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    options,
    refreshed,
):
    test_data = load_test_data(DATA_DIR / "heatpump_heat_curve")
    with mypyllant_aioresponses(test_data) as _:
        config_entry = MockConfigEntry(
            domain=DOMAIN, data=test_user_input, options=options
        )
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        daily_data_coordinator = hass.data[DOMAIN][config_entry.entry_id][
            "daily_data_coordinator"
        ]

        with mock.patch.object(
            daily_data_coordinator, "async_request_refresh"
        ) as refresh:
            async_fire_time_changed(
                hass,
                (dt_util.now() + timedelta(days=1)).replace(
                    hour=0, minute=30, second=0, microsecond=0
                ),
            )
            await hass.async_block_till_done()
        assert refresh.await_count == (1 if refreshed else 0)

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()


async def test_options_energy_refresh_conflict(hass):
    config_entry = get_config_entry()
    config_entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] == data_entry_flow.FlowResultType.FORM

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            OPTION_UPDATE_INTERVAL_DAILY: 7200,
            OPTION_REFRESH_ENERGY_NIGHTLY: True,
        },
    )
    assert result["type"] == data_entry_flow.FlowResultType.FORM
    assert result["errors"] == {"base": "energy_refresh_conflict"}

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={OPTION_REFRESH_ENERGY_NIGHTLY: True},
    )
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert config_entry.options[OPTION_REFRESH_ENERGY_NIGHTLY] is True
    assert OPTION_UPDATE_INTERVAL_DAILY not in config_entry.options


async def test_remove_stale_device(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
):
    test_data = load_test_data(DATA_DIR / "heatpump_heat_curve")
    with mypyllant_aioresponses(test_data) as _:
        config_entry = get_config_entry()
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

        device_registry = dr.async_get(hass)
        devices = dr.async_entries_for_config_entry(
            device_registry, config_entry.entry_id
        )
        assert devices
        for device in devices:
            if er.async_entries_for_device(er.async_get(hass), device.id):
                assert not await async_remove_config_entry_device(
                    hass, config_entry, device
                )

        stale = device_registry.async_get_or_create(
            config_entry_id=config_entry.entry_id,
            identifiers={(DOMAIN, "removed_room_device")},
        )
        assert await async_remove_config_entry_device(hass, config_entry, stale)

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()
