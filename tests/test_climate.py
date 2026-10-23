import json
from homeassistant.helpers.device_registry import DeviceInfo
from unittest import mock

import pytest as pytest
from homeassistant.components.climate import HVACMode, PRESET_NONE
from homeassistant.components.climate.const import (
    FAN_AUTO,
    FAN_LOW,
    FAN_OFF,
    FAN_ON,
    PRESET_BOOST,
)
from homeassistant.const import ATTR_TEMPERATURE
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_registry import DATA_REGISTRY, EntityRegistry
from homeassistant.loader import DATA_COMPONENTS, DATA_INTEGRATIONS

from myPyllant.api import MyPyllantAPI
from myPyllant.enums import (
    VentilationOperationModeVRC700,
    ZoneCurrentSpecialFunction,
    ZoneOperatingModeVRC700,
)
from pytest_homeassistant.common import MockConfigEntry
from myPyllant.tests.generate_test_data import DATA_DIR
from myPyllant.tests.utils import list_test_data, load_test_data

from custom_components.mypyllant.const import DOMAIN, OPTION_TIME_PROGRAM_OVERWRITE
from custom_components.mypyllant.coordinator import SystemCoordinator
from custom_components.mypyllant.climate import (
    ZoneClimate,
    async_setup_entry,
    ZONE_HVAC_ACTION_MAP,
    AmbisenseClimate,
)
from custom_components.mypyllant.ventilation_climate import VentilationClimate
from tests.utils import get_config_entry


@pytest.mark.parametrize("test_data", list_test_data(only_with_systems=True))
async def test_async_setup_climate(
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
        mock_async_register_entity_service = mock.Mock(return_value=None)
        async_add_entities_mock = mock.Mock(return_value=None)
        with mock.patch(
            "homeassistant.helpers.entity_platform.async_get_current_platform",
            side_effect=lambda *args, **kwargs: mock_async_register_entity_service,
        ):
            await async_setup_entry(hass, config_entry, async_add_entities_mock)
        async_add_entities_mock.assert_called()
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data", list_test_data(only_with_systems=True, only_with_active_zones=True)
)
async def test_zone_climate(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
    test_data,
):
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        climate = ZoneClimate(
            0,
            0,
            system_coordinator_mock,
            get_config_entry(),
            {},
        )
        assert isinstance(climate.device_info, DeviceInfo)
        assert isinstance(climate.extra_state_attributes, dict)
        assert isinstance(climate.target_temperature, float | int)
        # HA 2026.11 reads the native_* names, older releases the old ones
        assert climate.native_target_temperature == climate.target_temperature
        assert climate.native_target_temperature_low == climate.target_temperature_low
        assert climate.native_target_temperature_high == climate.target_temperature_high
        assert climate.native_current_temperature == climate.current_temperature
        assert climate._attr_native_temperature_unit == climate.temperature_unit
        assert isinstance(climate.extra_state_attributes, dict)

        await climate.set_holiday()
        await climate.cancel_holiday()
        await climate.set_quick_veto()
        await climate.async_set_hvac_mode(HVACMode.AUTO)
        await climate.async_set_temperature(**{ATTR_TEMPERATURE: 20})
        # TODO: Test logic of different calls depending on current new preset mode
        await climate.async_set_preset_mode(preset_mode=PRESET_NONE)
        system_coordinator_mock._debounced_refresh.async_cancel()

        zone_state = system_coordinator_mock.data[0].state["zones"][0]
        if "currentRoomTemperature" in zone_state:
            assert isinstance(climate.current_temperature, float)
        if "humidity" in zone_state:
            assert isinstance(climate.current_humidity, float)
        assert isinstance(climate.preset_modes, list)
        assert climate.hvac_mode in climate.hvac_modes
        assert climate.preset_mode in climate.preset_modes
        assert climate.hvac_action in ZONE_HVAC_ACTION_MAP.values()
        await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data_path",
    ["ventilation", "vrc700_ventilation.yaml"],
)
async def test_ventilation_climate(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
    test_data_path,
):
    test_data = load_test_data(DATA_DIR / test_data_path)
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        ventilation = VentilationClimate(
            0,
            0,
            system_coordinator_mock,
        )
        assert isinstance(ventilation.device_info, DeviceInfo)
        assert isinstance(ventilation.extra_state_attributes, dict)
        assert isinstance(ventilation.hvac_mode, HVACMode)
        assert isinstance(ventilation.fan_mode, str)

        if ventilation.ventilation.control_identifier.is_vrc700:
            # VRC700 only accepts DAY / SET_BACK / AUTO on the operation-mode
            # endpoint; OFF / NORMAL / REDUCED are rejected by the API, so they
            # must neither be advertised nor sent.
            assert ventilation.fan_modes == [FAN_ON, FAN_LOW, FAN_AUTO]
            with mock.patch.object(
                system_coordinator_mock.api, "set_ventilation_operation_mode"
            ) as mock_set:
                await ventilation.async_set_fan_mode(FAN_ON)
                assert mock_set.await_args is not None
                assert mock_set.await_args.args[1] == VentilationOperationModeVRC700.DAY
        else:
            await ventilation.async_set_fan_mode(FAN_OFF)

        system_coordinator_mock._debounced_refresh.async_cancel()
    await mocked_api.aiohttp_session.close()


async def test_vrc700_ventilation_hvac_mode(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
):
    """
    See https://github.com/signalkraft/mypyllant-component/issues/303
    """
    test_data = load_test_data(DATA_DIR / "vrc700_ventilation.yaml")
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        ventilation = VentilationClimate(0, 0, system_coordinator_mock)
        assert ventilation.hvac_mode == HVACMode.AUTO
        with mock.patch.object(
            system_coordinator_mock.api, "set_ventilation_operation_mode"
        ) as mock_set:
            await ventilation.async_set_hvac_mode(HVACMode.FAN_ONLY)
            assert mock_set.await_args is not None
            assert mock_set.await_args.args[1] == VentilationOperationModeVRC700.DAY
            await ventilation.async_set_hvac_mode(HVACMode.AUTO)
            assert mock_set.await_args.args[1] == VentilationOperationModeVRC700.AUTO

        # Not every system lists the ventilation unit in its devices
        system_coordinator_mock.data[0].devices = []
        assert isinstance(ventilation.name, str)
        system_coordinator_mock._debounced_refresh.async_cancel()
    await mocked_api.aiohttp_session.close()


async def test_vrc700_ventilation_boost(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
):
    """
    See https://github.com/signalkraft/mypyllant-component/issues/220
    """
    test_data = load_test_data(DATA_DIR / "vrc700_ventilation.yaml")
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        climate = ZoneClimate(0, 0, system_coordinator_mock, get_config_entry(), {})
        with (
            mock.patch.object(
                system_coordinator_mock.api, "set_ventilation_boost"
            ) as mock_set,
            mock.patch.object(
                system_coordinator_mock.api, "cancel_ventilation_boost"
            ) as mock_cancel,
        ):
            await climate.set_ventilation_boost()
            await climate.cancel_ventilation_boost()
        mock_set.assert_awaited_once()
        mock_cancel.assert_awaited_once()
        system_coordinator_mock._debounced_refresh.async_cancel()
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "test_data_path",
    ["ambisense", "ambisense2.yaml"],
)
async def test_ambisense_climate(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
    test_data_path,
):
    test_data = load_test_data(DATA_DIR / test_data_path)
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        ambisense = AmbisenseClimate(
            0,
            1,
            system_coordinator_mock,
            get_config_entry(),
            {},
        )
        assert isinstance(ambisense.device_info, DeviceInfo)
        assert isinstance(ambisense.extra_state_attributes, dict)
        assert isinstance(ambisense.hvac_mode, HVACMode)
        assert isinstance(ambisense.current_temperature, float)
        assert isinstance(ambisense.target_temperature, float)
        assert ambisense.native_current_temperature == ambisense.current_temperature
        assert ambisense.native_target_temperature == ambisense.target_temperature
        assert ambisense._attr_native_temperature_unit == ambisense.temperature_unit
        assert isinstance(ambisense.extra_state_attributes["devices"][0]["name"], str)
        time_program = ambisense.extra_state_attributes["time_program"]
        assert isinstance(time_program, dict)
        assert isinstance(time_program["monday"], list)
        assert set(time_program["monday"][0]) == {
            "start_time",
            "temperature_setpoint",
        }
        assert isinstance(json.dumps(time_program), str)

        await ambisense.async_turn_on()
        await ambisense.async_turn_off()
        await ambisense.async_set_temperature(temperature=20.0)
        await ambisense.async_set_hvac_mode(HVACMode.OFF)
        await ambisense.async_set_preset_mode(PRESET_NONE)
        with pytest.raises(ServiceValidationError):
            await ambisense.async_set_preset_mode(PRESET_BOOST)
        system_coordinator_mock._debounced_refresh.async_cancel()
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize(
    "operation_mode,expected_call",
    [
        (ZoneOperatingModeVRC700.AUTO, "set_manual_mode_setpoint"),
        # The day temperature doesn't apply in set back mode
        (ZoneOperatingModeVRC700.SET_BACK, "quick_veto_zone_temperature"),
    ],
)
async def test_vrc700_time_program_overwrite(
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    system_coordinator_mock: SystemCoordinator,
    operation_mode,
    expected_call,
):
    """
    VRC700 time programs have no setpoint per slot, so the day temperature is set instead, see
    https://github.com/signalkraft/mypyllant-component/issues/141
    """
    test_data = load_test_data(DATA_DIR / "vrc700")
    with mypyllant_aioresponses(test_data) as _:
        system_coordinator_mock.data = (
            await system_coordinator_mock._async_update_data()
        )
        climate = ZoneClimate(
            0,
            0,
            system_coordinator_mock,
            MockConfigEntry(
                domain=DOMAIN, options={OPTION_TIME_PROGRAM_OVERWRITE: True}
            ),
            {},
        )
        climate.zone.heating.operation_mode_heating = operation_mode
        climate.zone.cooling = None
        climate.zone.current_special_function = ZoneCurrentSpecialFunction.NONE
        with (
            mock.patch.object(
                system_coordinator_mock.api, expected_call
            ) as mock_expected,
            mock.patch.object(
                system_coordinator_mock.api, "set_time_program_temperature"
            ) as mock_time_program,
        ):
            await climate.async_set_temperature(
                **{
                    ATTR_TEMPERATURE: (
                        climate.zone.desired_room_temperature_setpoint_heating or 0
                    )
                    + 1
                }
            )
        mock_expected.assert_awaited_once()
        mock_time_program.assert_not_awaited()
        system_coordinator_mock._debounced_refresh.async_cancel()
    await mocked_api.aiohttp_session.close()
