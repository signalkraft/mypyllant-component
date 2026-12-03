from unittest import mock

import pytest
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_registry import DATA_REGISTRY, EntityRegistry
from homeassistant.loader import DATA_COMPONENTS, DATA_INTEGRATIONS

from custom_components.mypyllant.const import DOMAIN
from myPyllant.api import MyPyllantAPI
from myPyllant.enums import DHWCurrentSpecialFunction, DHWOperationMode
from myPyllant.tests.utils import list_test_data

from custom_components.mypyllant.water_heater import (
    DomesticHotWaterEntity,
    async_setup_entry,
)
from tests.utils import get_config_entry


@pytest.mark.parametrize(
    "test_data", list_test_data(only_with_systems=True, only_with_dhw=True)
)
async def test_async_setup_water_heater(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock,
    test_data,
):
    hass.data[DATA_COMPONENTS] = {}
    hass.data[DATA_INTEGRATIONS] = {}
    hass.data[DATA_REGISTRY] = EntityRegistry(hass)
    with mypyllant_aioresponses(test_data) as _:
        config_entry = get_config_entry()
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        hass.data[DOMAIN] = {
            config_entry.entry_id: {"system_coordinator": system_coordinator_mock}
        }
        async_add_entities_mock = mock.Mock(return_value=None)
        mock_async_register_entity_service = mock.Mock(return_value=None)
        with mock.patch(
            "homeassistant.helpers.entity_platform.async_get_current_platform",
            side_effect=lambda *args, **kwargs: mock_async_register_entity_service,
        ):
            await async_setup_entry(hass, config_entry, async_add_entities_mock)
        async_add_entities_mock.assert_called_once()
        assert len(async_add_entities_mock.call_args.args[0]) > 0
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data", list_test_data(only_with_systems=True, only_with_dhw=True)
)
async def test_water_heater(
    mypyllant_aioresponses, mocked_api: MyPyllantAPI, system_coordinator_mock, test_data
):
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )

        dhw = DomesticHotWaterEntity(0, 0, system_coordinator_mock, {})
        assert isinstance(dhw.device_info, DeviceInfo)
        assert isinstance(dhw.min_temp, (int, float, complex))
        assert isinstance(dhw.max_temp, (int, float, complex))
        if "currentTemperature" in test_data:
            assert isinstance(dhw.current_temperature, (int, float, complex))
        # HA 2026.11 reads the native_* names, older releases the old ones
        assert dhw.native_current_temperature == dhw.current_temperature
        assert dhw.native_target_temperature == dhw.target_temperature
        assert dhw._attr_native_temperature_unit == dhw.temperature_unit
        assert isinstance(dhw.operation_list, list)
        assert isinstance(dhw.extra_state_attributes, dict)
        assert dhw.current_operation in dhw.operation_list

        if dhw.domestic_hot_water.is_cylinder_boosting:
            with pytest.raises(ServiceValidationError):
                await dhw.async_set_temperature(**{ATTR_TEMPERATURE: 50})
        else:
            await dhw.async_set_temperature(**{ATTR_TEMPERATURE: 50})
        await dhw.async_set_operation_mode(
            operation_mode=DHWOperationMode("OFF").display_value
        )
        system_coordinator_mock._debounced_refresh.async_cancel()

        await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data", list_test_data(only_with_systems=True, only_with_dhw=True)
)
async def test_water_heater_set_temperature_during_boost(
    mypyllant_aioresponses, mocked_api: MyPyllantAPI, system_coordinator_mock, test_data
):
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )

        dhw = DomesticHotWaterEntity(0, 0, system_coordinator_mock, {})
        dhw.domestic_hot_water.current_special_function = (
            DHWCurrentSpecialFunction.CYLINDER_BOOST
        )
        with mock.patch.object(
            mocked_api, "set_domestic_hot_water_temperature"
        ) as set_temperature_mock:
            with pytest.raises(ServiceValidationError) as excinfo:
                await dhw.async_set_temperature(**{ATTR_TEMPERATURE: dhw.min_temp})
        assert excinfo.value.translation_key == "dhw_temperature_during_boost"
        set_temperature_mock.assert_not_called()

        await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data", list_test_data(only_with_systems=True, only_with_dhw=True)
)
async def test_water_heater_set_temperature_out_of_range(
    mypyllant_aioresponses, mocked_api: MyPyllantAPI, system_coordinator_mock, test_data
):
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )

        dhw = DomesticHotWaterEntity(0, 0, system_coordinator_mock, {})
        with mock.patch.object(
            mocked_api, "set_domestic_hot_water_temperature"
        ) as set_temperature_mock:
            for temperature in (dhw.min_temp - 1, dhw.max_temp + 1):
                with pytest.raises(ServiceValidationError) as excinfo:
                    await dhw.async_set_temperature(**{ATTR_TEMPERATURE: temperature})
                assert excinfo.value.translation_key == "dhw_temperature_out_of_range"
        set_temperature_mock.assert_not_called()

        await mocked_api.aiohttp_session.close()
