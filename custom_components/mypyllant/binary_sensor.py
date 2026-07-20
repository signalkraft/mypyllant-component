from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from myPyllant.models import System, AmbisenseDevice

from . import SystemCoordinator
from .data_act import async_setup_data_act_platform, create_data_act_binary_sensors
from .const import DOMAIN
from .utils import (
    EntityList,
    ZoneCoordinatorEntity,
    AmbisenseDeviceCoordinatorEntity,
    CircuitEntity,
)

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant, config: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the sensor platform."""
    coordinator: SystemCoordinator = hass.data[DOMAIN][config.entry_id][
        "system_coordinator"
    ]
    sensors: EntityList[BinarySensorEntity] = EntityList()

    # scf/iQconnect: separate data path, independent of the (empty for scf) coordinator.data
    from custom_components.mypyllant.scf_entity import ScfBinarySensor

    for scf_system in getattr(coordinator, "scf_systems", []):
        for point in scf_system.by_platform("binary_sensor"):
            sensors.append(lambda p=point: ScfBinarySensor(coordinator, p))

    if not coordinator.data:
        if not sensors:
            _LOGGER.warning("No system data, skipping binary sensors")
            return
        async_add_entities(sensors)  # type: ignore
        return
    async_setup_data_act_platform(
        hass, config, async_add_entities, create_data_act_binary_sensors
    )

    for index, system in enumerate(coordinator.data):
        sensors.append(lambda: ControlError(index, coordinator))
        sensors.append(lambda: ControlOnline(index, coordinator))
        sensors.append(lambda: FirmwareUpdateRequired(index, coordinator))
        sensors.append(lambda: FirmwareUpdateEnabled(index, coordinator))
        if system.eebus:
            sensors.append(lambda: EebusEnabled(index, coordinator))
            sensors.append(lambda: EebusCapable(index, coordinator))
        for circuit_index, _ in enumerate(system.circuits):
            sensors.append(
                lambda: CircuitIsCoolingAllowed(index, circuit_index, coordinator)
            )
        for zone_index, zone in enumerate(system.zones):
            if zone.is_manual_cooling_active is not None:
                sensors.append(
                    lambda: ZoneIsManualCoolingActive(index, zone_index, coordinator)
                )
        if system.ambisense_rooms:
            for room_index, room in enumerate(system.ambisense_rooms):
                for device in room.room_configuration.devices:
                    # Always created, low_bat or unreach can be temporarily unknown
                    sensors.append(
                        lambda: AmbisenseDeviceLowBattery(
                            index, room_index, device, coordinator
                        )
                    )
                    sensors.append(
                        lambda: AmbisenseDeviceUnreachable(
                            index, room_index, device, coordinator
                        )
                    )

    async_add_entities(sensors)  # type: ignore


class SystemControlEntity(CoordinatorEntity, BinarySensorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(coordinator)
        self.system_index = system_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def entity_category(self) -> EntityCategory | None:
        return EntityCategory.DIAGNOSTIC

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_home"

    @property
    def name_prefix(self) -> str:
        return f"{self.system.home.home_name or self.system.home.nomenclature}"

    @property
    def device_info(self) -> DeviceInfo | None:
        return DeviceInfo(identifiers={(DOMAIN, self.id_infix)})


class ControlError(SystemControlEntity):
    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def extra_state_attributes(self) -> Mapping[str, Any] | None:
        attr = {
            "diagnostic_trouble_codes": self.system.diagnostic_trouble_codes,
        }
        return attr

    @property
    def is_on(self) -> bool | None:
        # Trouble codes are only fetched when the option is enabled, otherwise they're unknown
        if self.system.diagnostic_trouble_codes is None:
            return None
        return self.system.has_diagnostic_trouble_codes

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Trouble Codes"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_control_error"

    @property
    def device_class(self) -> BinarySensorDeviceClass | None:
        return BinarySensorDeviceClass.PROBLEM


class ControlOnline(SystemControlEntity):
    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def is_on(self) -> bool | None:
        if self.system.connected is not None:
            return self.system.connected
        # The connection status is only fetched when the option is enabled,
        # otherwise the online state of the home is used
        online_state = self.system.home.extra_fields.get("online_state")
        if online_state is None:
            return None
        return online_state == "ONLINE"

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Online Status"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_control_online"

    @property
    def device_class(self) -> BinarySensorDeviceClass | None:
        return BinarySensorDeviceClass.CONNECTIVITY


class FirmwareUpdateRequired(SystemControlEntity):
    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def is_on(self) -> bool | None:
        return self.system.home.firmware.get("update_required", None)

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Firmware Update Required"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_firmware_update_required"

    @property
    def device_class(self) -> BinarySensorDeviceClass | None:
        return BinarySensorDeviceClass.UPDATE


class FirmwareUpdateEnabled(SystemControlEntity):
    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def is_on(self) -> bool | None:
        return self.system.home.firmware.get("update_enabled", None)

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Firmware Update Enabled"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_firmware_update_enabled"


class EebusCapable(SystemControlEntity):
    _attr_icon = "mdi:check-network"

    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def is_on(self) -> bool | None:
        return (
            self.system.eebus.get("spine_capable", False)
            if self.system.eebus
            else False
        )

    @property
    def name(self) -> str:
        return f"{self.name_prefix} EEBUS Capable"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_eebus_capable"


class EebusEnabled(SystemControlEntity):
    _attr_icon = "mdi:check-network"

    def __init__(
        self,
        system_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(system_index, coordinator)

    @property
    def is_on(self) -> bool | None:
        return (
            self.system.eebus.get("spine_enabled", False)
            if self.system.eebus
            else False
        )

    @property
    def name(self) -> str:
        return f"{self.name_prefix} EEBUS Enabled"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_eebus_enabled"


class CircuitIsCoolingAllowed(CircuitEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.circuit.is_cooling_allowed

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Cooling Allowed"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN} {self.id_infix}_cooling_allowed"


class ZoneIsManualCoolingActive(ZoneCoordinatorEntity, BinarySensorEntity):
    @property
    def is_on(self) -> bool | None:
        return self.zone.is_manual_cooling_active

    @property
    def name(self) -> str:
        return f"{self.name_prefix} Manual Cooling Active"

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN} {self.id_infix}_manual_cooling_active"


class AmbisenseDeviceLowBattery(AmbisenseDeviceCoordinatorEntity, BinarySensorEntity):
    def __init__(
        self,
        system_index: int,
        room_index: int,
        device: AmbisenseDevice,
        coordinator: SystemCoordinator,
    ) -> None:
        super().__init__(system_index, room_index, device, coordinator)

    @property
    def is_on(self) -> bool | None:
        device = self.device
        if device is None:
            return None
        return device.low_bat

    @property
    def unique_id(self) -> str:
        return self.unique_id_fragment + "_low_bat"

    @property
    def name(self) -> str:
        return f"{self.name_prefix} battery low"

    @property
    def device_class(self) -> BinarySensorDeviceClass:
        return BinarySensorDeviceClass.BATTERY


class AmbisenseDeviceUnreachable(AmbisenseDeviceCoordinatorEntity, BinarySensorEntity):
    def __init__(
        self,
        system_index: int,
        room_index: int,
        device: AmbisenseDevice,
        coordinator: SystemCoordinator,
    ) -> None:
        super().__init__(system_index, room_index, device, coordinator)

    @property
    def is_on(self) -> bool | None:
        device = self.device
        if device is None or device.unreach is None:
            return None
        return not device.unreach

    @property
    def unique_id(self) -> str:
        return self.unique_id_fragment + "_unreach"

    @property
    def name(self) -> str:
        return f"{self.name_prefix} reachable"

    @property
    def device_class(self) -> BinarySensorDeviceClass:
        return BinarySensorDeviceClass.CONNECTIVITY
