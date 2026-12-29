import datetime
import json
from pathlib import Path
from unittest import mock

import pytest
from homeassistant import data_entry_flow
from homeassistant.components.recorder.statistics import valid_statistic_id
from homeassistant.components.sensor import SensorStateClass
from homeassistant.util import dt as dt_util
from myPyllant.api import MyPyllantAPI
from myPyllant.data_act import DataActExport, DataActRecord
from myPyllant.models import DeviceDataBucket
from myPyllant.tests.utils import list_data_act_test_data, load_data_act_test_data
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.mypyllant.const import (
    DATA_ACT_KEEP_EXPORTS,
    DATA_ACT_NIGHTLY_HOUR,
    DOMAIN,
    ENERGY_SOURCE_DATA_ACT,
    OPTION_DATA_ACT_NIGHTLY,
    OPTION_ENERGY_SOURCE,
    OPTION_FETCH_DATA_ACT,
    SERVICE_DATA_ACT_EXPORT,
)
from custom_components.mypyllant.data_act import (
    DataActCoordinator,
    nightly_minute,
    parse_export,
    SERIES_NAMES,
    statistic_slug,
    store_export,
    stored_exports,
)
from custom_components.mypyllant.sensor import DataSensor
from tests.utils import get_config_entry, test_user_input

DATA_ACT_TEST_DATA = list_data_act_test_data()


def fixture_export(test_data: dict) -> DataActExport:
    data = load_data_act_test_data(test_data)
    assert data is not None
    return DataActExport.from_dict(data)


def config_entry_with_options(**options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Mock Title",
        data=test_user_input,
        options=options,
    )


def energy_export(day: int, value: float) -> DataActExport:
    return DataActExport(
        system_ids=["system"],
        records=[
            DataActRecord(
                topic="end-user-system-emf.inbound",
                timestamp=datetime.datetime(2026, 12, day, 12, tzinfo=datetime.UTC),
                message_value={
                    "eventPayload": {
                        "systemId": "system",
                        "deviceSerialNumber": "serial",
                        "ebusId": "HMU03",
                        "energyType": "CONSUMED_ELECTRICAL_ENERGY",
                        "operationMode": "HEATING",
                        "energyValue": value,
                    }
                },
            )
        ],
    )


def test_store_export_keeps_newest(tmp_path: Path) -> None:
    for day in range(1, DATA_ACT_KEEP_EXPORTS + 3):
        store_export(tmp_path, energy_export(day, day * 1000.0))
    store_export(tmp_path, DataActExport())
    files = stored_exports(tmp_path)
    assert len(files) == DATA_ACT_KEEP_EXPORTS
    assert files[-1].name == f"euda-data-2026-12-{DATA_ACT_KEEP_EXPORTS + 2:02d}.json"
    # Empty exports are stored, but never used
    assert (tmp_path / "euda-data-empty.json").exists()


def test_parse_export_uses_previous_export(tmp_path: Path) -> None:
    assert parse_export(tmp_path) is None
    store_export(tmp_path, energy_export(1, 1000.0))
    store_export(tmp_path, energy_export(2, 3000.0))
    data = parse_export(tmp_path)
    assert data is not None
    key = ("system", "serial", "CONSUMED_ELECTRICAL_ENERGY", "HEATING")
    assert data.energy_total(key) == 2000.0
    assert parse_export(tmp_path, DataActExport()) is None


def test_statistic_slug() -> None:
    slug = statistic_slug("a1-b2", "c3", "BuildPumpPWM")
    assert slug == "a1_b2_c3_build_pump_pwm"
    assert valid_statistic_id(f"{DOMAIN}:{slug}")
    assert 0 <= nightly_minute("entry") < 60


@pytest.mark.parametrize("test_data", DATA_ACT_TEST_DATA)
async def test_data_act_sensors(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    test_data,
    tmp_path,
) -> None:
    hass.config.config_dir = str(tmp_path)
    export = fixture_export(test_data)
    store_export(tmp_path / "mypyllant", export)

    with (
        mypyllant_aioresponses(test_data),
        mock.patch(
            "custom_components.mypyllant.data_act.async_add_external_statistics"
        ) as add_statistics,
        mock.patch("myPyllant.api.MyPyllantAPI.get_data_act_export") as get_export,
    ):
        config_entry = config_entry_with_options(**{OPTION_FETCH_DATA_ACT: True})
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

        # A stored export is used without downloading
        get_export.assert_not_called()
        statistic_ids = [
            c.args[1]["statistic_id"] for c in add_statistics.call_args_list
        ]
        assert statistic_ids
        assert all(valid_statistic_id(s) for s in statistic_ids)

        states = {
            s.entity_id: s
            for s in hass.states.async_all()
            if s.entity_id.startswith(("sensor.", "binary_sensor."))
        }
        totals = [s for e, s in states.items() if e.endswith("_total")]
        assert totals
        heat_total = next(
            s for e, s in states.items() if "heat_generated_heating_total" in e
        )
        assert float(heat_total.state) > 0
        assert "reading_time" in heat_total.attributes
        assert any(
            e.endswith("daily_compressor_runtime") and float(s.state) > 0
            for e, s in states.items()
        )
        assert any(e.endswith("daily_heating_energy_efficiency") for e in states)
        assert any(e.endswith("eu_data_act_export") for e in states)
        assert any(e.endswith("daily_grid_load_limitation") for e in states)

        # The API stays the energy source by default
        coordinator = hass.data[DOMAIN][config_entry.entry_id]["daily_data_coordinator"]
        assert coordinator.uses_data_act is False

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize("test_data", DATA_ACT_TEST_DATA)
async def test_data_act_energy_source(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    test_data,
    tmp_path,
) -> None:
    hass.config.config_dir = str(tmp_path)
    export = fixture_export(test_data)
    store_export(tmp_path / "mypyllant", export)

    with (
        mypyllant_aioresponses(test_data),
        mock.patch(
            "custom_components.mypyllant.data_act.async_add_external_statistics"
        ),
        mock.patch(
            "myPyllant.api.MyPyllantAPI.get_data_by_device"
        ) as get_data_by_device,
    ):
        config_entry = config_entry_with_options(
            **{
                OPTION_FETCH_DATA_ACT: True,
                OPTION_ENERGY_SOURCE: ENERGY_SOURCE_DATA_ACT,
            }
        )
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()

        get_data_by_device.assert_not_called()
        entry_data = hass.data[DOMAIN][config_entry.entry_id]
        daily = entry_data["daily_data_coordinator"]
        data_act: DataActCoordinator = entry_data["data_act_coordinator"]
        assert daily.uses_data_act is True
        assert data_act.data is not None

        system_id = next(iter(daily.data))
        checked = 0
        for de_index, devices_data in enumerate(daily.data[system_id]["devices_data"]):
            for da_index, device_data in enumerate(devices_data):
                key = (
                    system_id,
                    device_data.device.device_serial_number,
                    device_data.energy_type,
                    device_data.operation_mode,
                )
                sensor = DataSensor(system_id, de_index, da_index, daily)
                sensor.hass = hass
                assert sensor.state_class == SensorStateClass.TOTAL
                assert sensor.native_value == round(data_act.data.energy_total(key), -1)
                if device_data.data:
                    assert sensor.last_reset == device_data.data[0].start_date
                    checked += 1
        assert checked

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize("test_data", DATA_ACT_TEST_DATA)
async def test_data_act_first_and_nightly_export(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    test_data,
    tmp_path,
) -> None:
    hass.config.config_dir = str(tmp_path)
    export = fixture_export(test_data)

    with (
        mypyllant_aioresponses(test_data),
        mock.patch(
            "custom_components.mypyllant.data_act.async_add_external_statistics"
        ),
        mock.patch(
            "myPyllant.api.MyPyllantAPI.get_data_act_export", return_value=export
        ) as get_export,
    ):
        config_entry = config_entry_with_options(
            **{OPTION_FETCH_DATA_ACT: True, OPTION_DATA_ACT_NIGHTLY: True}
        )
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        # The first export runs as a background task
        await hass.async_block_till_done(wait_background_tasks=True)

        # Without a stored export, the first one is downloaded right away and its sensors are added
        assert get_export.call_count == 1
        assert stored_exports(tmp_path / "mypyllant")
        assert any(
            s.entity_id.endswith("daily_compressor_runtime")
            for s in hass.states.async_all()
        )

        async_fire_time_changed(
            hass,
            (dt_util.now() + datetime.timedelta(days=1)).replace(
                hour=DATA_ACT_NIGHTLY_HOUR,
                minute=nightly_minute(config_entry.entry_id),
                second=0,
                microsecond=0,
            ),
        )
        await hass.async_block_till_done()
        assert get_export.call_count == 2

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()


@pytest.mark.parametrize("test_data", DATA_ACT_TEST_DATA)
async def test_data_act_service_updates_sensors(
    hass,
    mypyllant_aioresponses,
    mocked_api: MyPyllantAPI,
    test_data,
    tmp_path,
) -> None:
    hass.config.config_dir = str(tmp_path)
    export = fixture_export(test_data)
    store_export(tmp_path / "mypyllant", export)

    with (
        mypyllant_aioresponses(test_data),
        mock.patch(
            "custom_components.mypyllant.data_act.async_add_external_statistics"
        ),
        mock.patch(
            "myPyllant.api.MyPyllantAPI.get_data_act_export", return_value=export
        ) as get_export,
    ):
        config_entry = config_entry_with_options(**{OPTION_FETCH_DATA_ACT: True})
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        data_act: DataActCoordinator = hass.data[DOMAIN][config_entry.entry_id][
            "data_act_coordinator"
        ]
        listener = mock.Mock()
        data_act.async_add_listener(listener)

        result = await hass.services.async_call(
            DOMAIN,
            SERVICE_DATA_ACT_EXPORT,
            {},
            blocking=True,
            return_response=True,
        )
        assert get_export.call_count == 1
        assert result["file"].endswith(export.file_name)
        assert json.loads(Path(result["file"]).read_text())["system_ids"]
        listener.assert_called()

        await hass.config_entries.async_unload(config_entry.entry_id)
    await mocked_api.aiohttp_session.close()


async def test_options_data_act_required(hass) -> None:
    config_entry = get_config_entry()
    config_entry.add_to_hass(hass)
    for user_input in (
        {OPTION_DATA_ACT_NIGHTLY: True},
        {OPTION_ENERGY_SOURCE: ENERGY_SOURCE_DATA_ACT},
    ):
        result = await hass.config_entries.options.async_init(config_entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], user_input=user_input
        )
        assert result["type"] == data_entry_flow.FlowResultType.FORM
        assert result["errors"] == {"base": "data_act_required"}

    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={
            OPTION_FETCH_DATA_ACT: True,
            OPTION_DATA_ACT_NIGHTLY: True,
            OPTION_ENERGY_SOURCE: ENERGY_SOURCE_DATA_ACT,
        },
    )
    assert result["type"] == data_entry_flow.FlowResultType.CREATE_ENTRY
    assert config_entry.options[OPTION_ENERGY_SOURCE] == ENERGY_SOURCE_DATA_ACT


@pytest.mark.parametrize("test_data", DATA_ACT_TEST_DATA)
async def test_import_series_statistics(hass, test_data) -> None:
    """
    Runs Home Assistant's own validation of statistic ids, units and timestamps, without a recorder
    """
    from custom_components.mypyllant.data_act import async_import_series_statistics

    data = fixture_export(test_data).parse()
    with mock.patch(
        "homeassistant.components.recorder.statistics.get_instance"
    ) as get_instance:
        async_import_series_statistics(hass, data, mock.Mock(data=[]))
    imports = get_instance.return_value.async_import_statistics.call_args_list
    assert len(imports) == len(data.series)
    metadata = {c.args[0]["statistic_id"]: c.args[0] for c in imports}
    names = [m["name"] for m in metadata.values()]
    assert len(names) == len(set(names)), "Every statistic needs its own name"
    assert all(key.name in SERIES_NAMES for key in data.series)
    key, values = next(
        (k, v) for k, v in data.series.items() if k.name == "CompressorFrequencySignal"
    )
    statistic_id = f"{DOMAIN}:{statistic_slug(key.system_id, key.device_id, key.name)}"
    assert metadata[statistic_id]["unit_class"] == "frequency"
    statistics = next(
        list(c.args[1]) for c in imports if c.args[0]["statistic_id"] == statistic_id
    )
    assert len(statistics) == 24
    assert max(s["max"] for s in statistics) == max(v for _, v in values)


def test_data_act_daily_energy_uses_last_day() -> None:
    # An export spanning two days must not add both days to the daily value (#555)
    start = datetime.datetime(2026, 12, 18, tzinfo=datetime.UTC)
    buckets = [
        DeviceDataBucket(
            start_date=start + datetime.timedelta(hours=h),
            end_date=start + datetime.timedelta(hours=h + 1),
            value=1000.0 if h < 24 else 500.0,
        )
        for h in range(48)
    ]
    device_data = mock.MagicMock(data=buckets)
    coordinator = mock.MagicMock(uses_data_act=True)
    coordinator.data = {"system": {"devices_data": [[device_data]]}}
    with mock.patch.object(DataSensor, "name", None):
        sensor = DataSensor("system", 0, 0, coordinator)
    assert sensor.native_value == 12000.0
    assert sensor.last_reset == start + datetime.timedelta(days=1)
