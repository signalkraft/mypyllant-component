"""
Sensors and long-term statistics from Vaillant's EU Data Act portal

The portal exports the previous day's raw data (energy meters, eBUS readings), so everything here is at least a day old.
Values are shown as daily summaries and imported as hourly statistics with their original timestamps.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.recorder.statistics import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
    async_add_external_statistics,
)
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
    DataUpdateCoordinator,
)
from myPyllant.data_act import (
    DataActData,
    DataActExport,
    DeviceSummary,
    EnergyKey,
    EnergyReading,
    SystemSummary,
)

from .const import (
    DATA_ACT_EXPORT_DIR,
    DATA_ACT_KEEP_EXPORTS,
    DOMAIN,
)

if TYPE_CHECKING:
    from myPyllant.api import MyPyllantAPI
    from myPyllant.models import Device, System

    from .coordinator import SystemCoordinator

_LOGGER = logging.getLogger(__name__)

EXPORT_FILE_RE = re.compile(r"^euda-data-\d{4}-\d{2}-\d{2}\.json$")

# Names and statistic metadata of the eBUS time series parsed by myPyllant
SERIES_NAMES = {
    "CompressorFrequencySignal": "Compressor Frequency",
    "FanUnitAirInletTemperature": "Air Inlet Temperature",
    "FlowTemperatureSensor": "Flow Temperature",
    "ReturnTemperatureSensor": "Return Temperature",
    "BuildPumpPWM": "Pump PWM",
    "waterPressure": "Water Pressure",
    # Status values of boilers (and the hydraulic module of heat pumps)
    "flowTemperature": "Flow Temperature (Status)",
    "returnTemperature": "Return Temperature (Status)",
    "modulationValue1": "Modulation",
    "modulationValue2": "Modulation 2",
}
UNIT_CLASSES = {
    UnitOfTemperature.CELSIUS: "temperature",
    UnitOfPressure.BAR: "pressure",
    UnitOfFrequency.HERTZ: "frequency",
    PERCENTAGE: "unitless",
}


def export_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DATA_ACT_EXPORT_DIR))


def stored_exports(directory: Path) -> list[Path]:
    """
    Stored exports, oldest first
    """
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if EXPORT_FILE_RE.match(p.name))


def store_export(directory: Path, export: DataActExport) -> Path:
    """
    Writes an export and deletes all but the newest DATA_ACT_KEEP_EXPORTS
    """
    directory.mkdir(exist_ok=True)
    path = directory / export.file_name
    with path.open("w") as fh:
        json.dump(export.to_dict(), fh)
    for old in stored_exports(directory)[:-DATA_ACT_KEEP_EXPORTS]:
        _LOGGER.debug("Deleting old EU Data Act export %s", old)
        old.unlink(missing_ok=True)
    return path


def load_export(path: Path) -> DataActExport:
    with path.open() as fh:
        return DataActExport.from_dict(json.load(fh))


def parse_export(
    directory: Path, export: DataActExport | None = None
) -> DataActData | None:
    """
    Parses an export, or the newest stored one, with the stored export before it as baseline for energy meters

    If days are missing in between, their energy is counted in the first hour
    """
    files = stored_exports(directory)
    if export is None:
        if not files:
            return None
        export = load_export(files[-1])
    if not export.records:
        return None
    previous_files = [f for f in files if f.name < export.file_name]
    previous = load_export(previous_files[-1]) if previous_files else None
    return export.parse(previous)


def nightly_minute(entry_id: str) -> int:
    """
    Spreads the nightly export of all installations over an hour
    """
    return (
        int(hashlib.sha1(entry_id.encode(), usedforsecurity=False).hexdigest(), 16) % 60
    )


class DataActCoordinator(DataUpdateCoordinator[DataActData | None]):
    """
    Holds the parsed newest export, it's only updated by `async_fetch()`
    """

    def __init__(self, hass: HomeAssistant, api: MyPyllantAPI, entry: ConfigEntry):
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name="myVAILLANT EU Data Act",
            update_interval=None,
        )
        self.api = api
        self.energy_meters: dict[EnergyKey, EnergyReading] = {}

    def _set_data(self, data: DataActData | None) -> None:
        self.energy_meters = data.latest_energy_readings() if data else {}
        self.async_set_updated_data(data)

    async def async_load_stored(self) -> None:
        """
        Loads the newest stored export, without downloading anything
        """
        try:
            data = await self.hass.async_add_executor_job(
                parse_export, export_dir(self.hass)
            )
        except (OSError, ValueError, KeyError):
            _LOGGER.warning("Could not load stored EU Data Act export", exc_info=True)
            data = None
        self._set_data(data)

    async def async_fetch(self) -> tuple[DataActExport, Path]:
        """
        Downloads, stores and parses the previous day's export

        Raises the errors of `MyPyllantAPI.get_data_act_export()`
        """
        export = await self.api.get_data_act_export()
        path, data = await self.hass.async_add_executor_job(
            store_and_parse_export, export_dir(self.hass), export
        )
        self._set_data(data)
        return export, path

    async def _async_update_data(self) -> DataActData | None:
        return self.data


def store_and_parse_export(
    directory: Path, export: DataActExport
) -> tuple[Path, DataActData | None]:
    path = store_export(directory, export)
    return path, parse_export(directory, export)


def find_system(system_coordinator: SystemCoordinator, system_id: str) -> System | None:
    return next((s for s in system_coordinator.data or [] if s.id == system_id), None)


def find_device(
    system: System | None,
    device_uuid: str | None = None,
    serial_number: str | None = None,
) -> tuple[int, Device] | tuple[None, None]:
    if system is None:
        return None, None
    for index, device in enumerate(system.devices):
        if (device_uuid and device.device_uuid == device_uuid) or (
            serial_number and device.device_serial_number == serial_number
        ):
            return index, device
    return None, None


def home_name(system: System | None) -> str:
    if system is None:
        return ""
    return system.home.home_name or system.home.nomenclature


def statistic_slug(*parts: str) -> str:
    slug = "_".join(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", p) for p in parts).lower()
    slug = re.sub(r"[^a-z0-9]+", "_", slug)
    return re.sub(r"_+", "_", slug).strip("_")


@callback
def async_import_series_statistics(
    hass: HomeAssistant,
    data: DataActData | None,
    system_coordinator: SystemCoordinator,
) -> None:
    """
    Imports eBUS time series as hourly mean/min/max statistics with their original timestamps
    """
    if data is None:
        return
    for key, values in data.series.items():
        hourly: dict[datetime, list[float]] = {}
        for timestamp, value in values:
            hour = timestamp.replace(minute=0, second=0, microsecond=0)
            hourly.setdefault(hour, []).append(value)
        if not hourly:
            continue
        system = find_system(system_coordinator, key.system_id)
        de_index, device = find_device(system, device_uuid=key.device_id)
        device_name = (
            f"Device {de_index} {device.name_display}"
            if device is not None
            else key.ebus_id
        )
        statistic_id = (
            f"{DOMAIN}:{statistic_slug(key.system_id, key.device_id, key.name)}"
        )
        try:
            async_add_external_statistics(
                hass,
                StatisticMetaData(
                    mean_type=StatisticMeanType.ARITHMETIC,
                    has_sum=False,
                    name=f"{home_name(system)} {device_name} "
                    f"{SERIES_NAMES.get(key.name, key.name)} (EU Data Act)".strip(),
                    source=DOMAIN,
                    statistic_id=statistic_id,
                    unit_class=UNIT_CLASSES.get(key.unit),
                    unit_of_measurement=key.unit,
                ),
                [
                    StatisticData(
                        start=hour,
                        mean=round(sum(v) / len(v), 2),
                        min=min(v),
                        max=max(v),
                    )
                    for hour, v in sorted(hourly.items())
                ],
            )
        except Exception:  # noqa: BLE001
            _LOGGER.warning(
                "Could not import EU Data Act statistics %s",
                statistic_id,
                exc_info=True,
            )


class DataActEntity(CoordinatorEntity[DataActCoordinator]):
    """
    Entity of a system, or of one of its devices, with values from the newest EU Data Act export
    """

    def __init__(
        self,
        coordinator: DataActCoordinator,
        system_coordinator: SystemCoordinator,
        system_id: str,
        device_uuid: str | None = None,
        serial_number: str | None = None,
        ebus_id: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.system_id = system_id
        self.system = find_system(system_coordinator, system_id)
        self.de_index: int | None
        self.device: Device | None
        self.de_index, self.device = find_device(
            self.system, device_uuid, serial_number
        )
        self.ebus_id = ebus_id

    @property
    def name_prefix(self) -> str:
        if self.device is not None:
            return f"{home_name(self.system)} Device {self.de_index} {self.device.name_display}"
        if self.ebus_id:
            return f"{home_name(self.system)} {self.ebus_id}"
        return home_name(self.system)

    @property
    def id_infix(self) -> str:
        if self.device is not None:
            return f"{self.system_id}_device_{self.device.device_uuid}"
        if self.ebus_id:
            return f"{self.system_id}_{self.ebus_id}"
        return f"{self.system_id}_home"

    @property
    def device_info(self) -> DeviceInfo:
        if self.device is not None:
            return DeviceInfo(
                identifiers={
                    (DOMAIN, f"{self.system_id}_device_{self.device.device_uuid}")
                }
            )
        return DeviceInfo(identifiers={(DOMAIN, f"{self.system_id}_home")})

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.coordinator.data is None:
            return None
        return {
            "data_start": self.coordinator.data.start,
            "data_end": self.coordinator.data.end,
        }


class DataActEnergyMeterSensor(DataActEntity, SensorEntity):
    """
    Lifetime energy meter, as shown on the device

    Without state class, its statistics would count yesterday's energy at the time of the download.
    The hourly statistics of the energy sensors are the ones for the energy dashboard.
    """

    _attr_device_class = SensorDeviceClass.ENERGY
    _attr_native_unit_of_measurement = UnitOfEnergy.WATT_HOUR
    _attr_suggested_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR
    _attr_suggested_display_precision = 0

    def __init__(
        self,
        coordinator: DataActCoordinator,
        system_coordinator: SystemCoordinator,
        key: EnergyKey,
    ) -> None:
        self.key = key
        reading = coordinator.energy_meters[key]
        super().__init__(
            coordinator,
            system_coordinator,
            key[0],
            serial_number=key[1],
            ebus_id=reading.ebus_id,
        )

    @property
    def reading(self) -> EnergyReading | None:
        return self.coordinator.energy_meters.get(self.key)

    @property
    def name(self) -> str:
        energy_type = self.key[2].replace("_", " ").title()
        operation_mode = self.key[3].replace("_", " ").title()
        return f"{self.name_prefix} {energy_type} {operation_mode} Total"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_data_act_{self.key[2]}_{self.key[3]}_total".lower()

    @property
    def native_value(self) -> float | None:
        return self.reading.value if self.reading else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attributes = super().extra_state_attributes or {}
        if self.reading:
            attributes["reading_time"] = self.reading.timestamp
        return attributes


def _hours(value: timedelta | None) -> float | None:
    return round(value.total_seconds() / 3600, 2) if value is not None else None


@dataclass(frozen=True)
class SummaryDescription:
    key: str
    name: str
    value_fn: Callable[[Any], Any]
    unit: str | None = None
    device_class: SensorDeviceClass | None = None
    state_class: SensorStateClass | None = SensorStateClass.MEASUREMENT
    attributes_fn: Callable[[Any], dict[str, Any]] | None = None
    entity_category: EntityCategory | None = None


DEVICE_SUMMARIES: tuple[SummaryDescription, ...] = (
    SummaryDescription(
        "daily_compressor_runtime",
        "Daily Compressor Runtime",
        lambda s: _hours(s.compressor_runtime),
        UnitOfTime.HOURS,
        SensorDeviceClass.DURATION,
        attributes_fn=lambda s: {
            "status_minutes": {
                status: round(d.total_seconds() / 60)
                for status, d in s.status_durations.items()
            }
        },
    ),
    SummaryDescription(
        "daily_compressor_runtime_heating",
        "Daily Compressor Runtime Heating",
        lambda s: _hours(s.compressor_runtime_heating),
        UnitOfTime.HOURS,
        SensorDeviceClass.DURATION,
    ),
    SummaryDescription(
        "daily_compressor_runtime_domestic_hot_water",
        "Daily Compressor Runtime Domestic Hot Water",
        lambda s: _hours(s.compressor_runtime_domestic_hot_water),
        UnitOfTime.HOURS,
        SensorDeviceClass.DURATION,
    ),
    SummaryDescription(
        "daily_compressor_starts",
        "Daily Compressor Starts",
        lambda s: s.compressor_starts,
    ),
    SummaryDescription(
        "daily_mean_compressor_frequency",
        "Daily Mean Compressor Frequency",
        lambda s: s.compressor_frequency_mean,
        UnitOfFrequency.HERTZ,
        SensorDeviceClass.FREQUENCY,
    ),
    SummaryDescription(
        "daily_max_compressor_frequency",
        "Daily Max Compressor Frequency",
        lambda s: s.compressor_frequency_max,
        UnitOfFrequency.HERTZ,
        SensorDeviceClass.FREQUENCY,
    ),
    SummaryDescription(
        "daily_mean_air_inlet_temperature",
        "Daily Mean Air Inlet Temperature",
        lambda s: s.air_inlet_temperature_mean,
        UnitOfTemperature.CELSIUS,
        SensorDeviceClass.TEMPERATURE,
        attributes_fn=lambda s: {
            "min": s.air_inlet_temperature_min,
            "max": s.air_inlet_temperature_max,
        },
    ),
    SummaryDescription(
        "daily_min_water_pressure",
        "Daily Min Water Pressure",
        lambda s: s.water_pressure_min,
        UnitOfPressure.BAR,
        SensorDeviceClass.PRESSURE,
    ),
    SummaryDescription(
        "compressor_operating_hours",
        "Compressor Operating Hours",
        lambda s: s.compressor_operating_hours,
        UnitOfTime.HOURS,
        SensorDeviceClass.DURATION,
        SensorStateClass.TOTAL_INCREASING,
    ),
    SummaryDescription(
        "daily_faults",
        "Daily Faults",
        lambda s: len(s.faults) if s.faults is not None else None,
        attributes_fn=lambda s: {"fault_codes": s.faults},
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)

SYSTEM_SUMMARIES: tuple[SummaryDescription, ...] = (
    SummaryDescription(
        "daily_heating_energy_efficiency",
        "Daily Heating Energy Efficiency",
        lambda s: s.heating_efficiency,
    ),
    SummaryDescription(
        "daily_domestic_hot_water_energy_efficiency",
        "Daily Domestic Hot Water Energy Efficiency",
        lambda s: s.domestic_hot_water_efficiency,
    ),
)


class DataActSummarySensor(DataActEntity, SensorEntity):
    def __init__(
        self,
        coordinator: DataActCoordinator,
        system_coordinator: SystemCoordinator,
        description: SummaryDescription,
        system_id: str,
        device_uuid: str | None = None,
        ebus_id: str | None = None,
    ) -> None:
        super().__init__(
            coordinator,
            system_coordinator,
            system_id,
            device_uuid=device_uuid,
            ebus_id=ebus_id,
        )
        self.description = description
        self.device_uuid = device_uuid
        self._attr_native_unit_of_measurement = description.unit
        self._attr_device_class = description.device_class
        self._attr_state_class = description.state_class
        self._attr_entity_category = description.entity_category

    @property
    def summary(self) -> DeviceSummary | SystemSummary | None:
        if self.coordinator.data is None:
            return None
        if self.device_uuid is None:
            return next(
                (
                    s
                    for s in self.coordinator.data.system_summaries
                    if s.system_id == self.system_id
                ),
                None,
            )
        return next(
            (
                s
                for s in self.coordinator.data.device_summaries
                if s.device_id == self.device_uuid
            ),
            None,
        )

    @property
    def name(self) -> str:
        return f"{self.name_prefix} {self.description.name}"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_data_act_{self.description.key}"

    @property
    def native_value(self) -> Any:
        summary = self.summary
        return self.description.value_fn(summary) if summary else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attributes = super().extra_state_attributes or {}
        summary = self.summary
        if summary and self.description.attributes_fn:
            attributes.update(self.description.attributes_fn(summary))
        return attributes


class DataActExportSensor(DataActEntity, SensorEntity):
    """
    End of the newest export's data, to see how old the EU Data Act values are
    """

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def name(self) -> str:
        return f"{self.name_prefix} EU Data Act Export"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_data_act_export"

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.data.end if self.coordinator.data else None


class DataActLoadLimitationBinarySensor(DataActEntity, BinarySensorEntity):
    """
    Whether the grid operator limited the system's power (§14a EnWG) at any time of the export's day
    """

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Daily Grid Load Limitation"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_data_act_load_limitation"

    @property
    def is_on(self) -> bool | None:
        if self.coordinator.data is None:
            return None
        return next(
            (
                s.load_limitation_active
                for s in self.coordinator.data.system_summaries
                if s.system_id == self.system_id
            ),
            None,
        )


def create_data_act_sensors(
    coordinator: DataActCoordinator, system_coordinator: SystemCoordinator
) -> list[SensorEntity]:
    data = coordinator.data
    if data is None:
        return []
    sensors: list[SensorEntity] = []
    for system_id in data.system_ids:
        if find_system(system_coordinator, system_id) is None:
            continue
        sensors.append(DataActExportSensor(coordinator, system_coordinator, system_id))
        for key in coordinator.energy_meters:
            if key[0] == system_id:
                sensors.append(
                    DataActEnergyMeterSensor(coordinator, system_coordinator, key)
                )
        for system_summary in data.system_summaries:
            if system_summary.system_id != system_id:
                continue
            for description in SYSTEM_SUMMARIES:
                if description.value_fn(system_summary) is not None:
                    sensors.append(
                        DataActSummarySensor(
                            coordinator, system_coordinator, description, system_id
                        )
                    )
        for device_summary in data.device_summaries:
            if device_summary.system_id != system_id:
                continue
            for description in DEVICE_SUMMARIES:
                if description.value_fn(device_summary) is not None:
                    sensors.append(
                        DataActSummarySensor(
                            coordinator,
                            system_coordinator,
                            description,
                            system_id,
                            device_uuid=device_summary.device_id,
                            ebus_id=device_summary.ebus_id,
                        )
                    )
    return sensors


def create_data_act_binary_sensors(
    coordinator: DataActCoordinator, system_coordinator: SystemCoordinator
) -> list[BinarySensorEntity]:
    if coordinator.data is None:
        return []
    return [
        DataActLoadLimitationBinarySensor(coordinator, system_coordinator, s.system_id)
        for s in coordinator.data.system_summaries
        if s.load_limitation_active is not None
        and find_system(system_coordinator, s.system_id) is not None
    ]


@callback
def async_setup_data_act_platform(
    hass: HomeAssistant,
    config: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    create: Callable[[DataActCoordinator, SystemCoordinator], list[Any]],
) -> None:
    """
    Adds EU Data Act entities now, or after the first export if there's none yet
    """
    entry_data = hass.data[DOMAIN][config.entry_id]
    coordinator: DataActCoordinator | None = entry_data.get("data_act_coordinator")
    if coordinator is None:
        return
    system_coordinator: SystemCoordinator = entry_data["system_coordinator"]
    if coordinator.data is not None:
        async_add_entities(create(coordinator, system_coordinator))
        return

    unsubscribe: CALLBACK_TYPE | None = None

    @callback
    def stop_listening() -> None:
        nonlocal unsubscribe
        if unsubscribe:
            unsubscribe()
            unsubscribe = None

    @callback
    def on_update() -> None:
        if coordinator.data is None:
            return
        stop_listening()
        entities: list[Entity] = create(coordinator, system_coordinator)
        async_add_entities(entities)

    unsubscribe = coordinator.async_add_listener(on_update)
    config.async_on_unload(stop_listening)
