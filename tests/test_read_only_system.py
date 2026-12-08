"""Systems without a supported controller (control identifier "none") only have devices
and energy data. Setup must work and only create entities that have data."""

import logging

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from myPyllant.api import MyPyllantAPI
from myPyllant.tests.utils import list_test_data

from custom_components.mypyllant.const import DOMAIN
from tests.utils import get_config_entry


def as_read_only(test_data: dict) -> dict:
    for system_id in test_data:
        if system_id not in ("_directory", "homes"):
            test_data[system_id]["control_identifier"] = {"controlIdentifier": "none"}
    return test_data


@pytest.mark.parametrize("test_data", list_test_data(only_with_systems=True))
async def test_read_only_system_setup(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    test_data,
    caplog,
):
    test_data = as_read_only(test_data)
    with mypyllant_aioresponses(test_data) as _:
        config_entry = get_config_entry()
        config_entry.add_to_hass(hass)
        with caplog.at_level(logging.WARNING):
            await hass.config_entries.async_setup(config_entry.entry_id)
            await hass.async_block_till_done()
        assert config_entry.state is ConfigEntryState.LOADED
        errors = [
            r
            for r in caplog.records
            if r.levelno >= logging.ERROR and "mypyllant" in r.name.lower()
        ]
        assert not errors, [r.getMessage() for r in errors]

        coordinator = hass.data[DOMAIN][config_entry.entry_id]["system_coordinator"]
        if coordinator.data:
            assert all(s.is_read_only for s in coordinator.data)
            entities = er.async_entries_for_config_entry(
                er.async_get(hass), config_entry.entry_id
            )
            domains = {e.domain for e in entities}
            assert not domains & {
                "climate",
                "water_heater",
                "calendar",
                "switch",
                "datetime",
                "number",
            }
            assert any("energy" in e.entity_id for e in entities)
        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()
