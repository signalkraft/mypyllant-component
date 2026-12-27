from __future__ import annotations

import logging
import re
import typing
from asyncio.exceptions import CancelledError
from collections.abc import MutableSequence
from datetime import datetime, timedelta, timezone, tzinfo
from typing import TypeVar

from aiohttp.client_exceptions import ClientResponseError
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from custom_components.mypyllant.const import (
    DOMAIN,
    OPTION_DEFAULT_HOLIDAY_DURATION,
    OPTION_DEFAULT_HOLIDAY_SETPOINT,
    OPTION_DEFAULT_MANUAL_COOLING_DURATION,
    DEFAULT_HOLIDAY_SETPOINT,
    DEFAULT_MANUAL_COOLING_DURATION,
)
from myPyllant.const import DEFAULT_HOLIDAY_DURATION
from myPyllant.http_client import AuthenticationFailed, AuthenticationFailedReason

if typing.TYPE_CHECKING:
    from custom_components.mypyllant.coordinator import SystemCoordinator
    from myPyllant.api import MyPyllantAPI
    from myPyllant.models import (
        System,
        DomesticHotWater,
        Zone,
        AmbisenseRoom,
        AmbisenseDevice,
        Circuit,
        Ventilation,
    )

logger = logging.getLogger(__name__)

_T = TypeVar("_T")


class EntityList(MutableSequence[_T | typing.Callable[[], _T]]):
    """
    A list that takes a callable for the item value, calls it, and logs exceptions without raising them
    When adding multiple entities in a setup function, an error on one entity
    doesn't prevent the others from being added
    """

    def __init__(self, *args):
        self.list = list()
        self.extend(list(args))

    def __len__(self):
        return len(self.list)

    def __getitem__(self, i):
        return self.list[i]

    def __delitem__(self, i):
        del self.list[i]

    def __setitem__(self, i, value):
        value, raised = self.call_and_log(value)
        if not raised:
            self.list[i] = value
        else:
            del self.list[i]

    def call_and_log(self, value):
        if callable(value):
            try:
                return value(), False
            except Exception as e:
                logger.error(f"Error initializing entity: {e}", exc_info=e)
                return None, True
        else:
            return value, False

    def append(self, value):
        value, raised = self.call_and_log(value)
        if not raised:
            self.list.append(value)

    def insert(self, i, value):
        value, raised = self.call_and_log(value)
        if not raised:
            self.list.insert(i, self.call_and_log(value))

    def __str__(self):
        return str(self.list)


class SystemCoordinatorEntity(CoordinatorEntity):
    coordinator: "SystemCoordinator"

    def __init__(self, index: int, coordinator: "SystemCoordinator") -> None:
        super().__init__(coordinator)
        self.index = index

    @property
    def system(self) -> "System":
        return self.coordinator.data[self.index]

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_home"

    @property
    def name_prefix(self) -> str:
        return f"{self.system.home.home_name or self.system.home.nomenclature}"

    @property
    def device_info(self) -> DeviceInfo | None:
        return DeviceInfo(identifiers={(DOMAIN, self.id_infix)})


class HolidayEntity(SystemCoordinatorEntity):
    def __init__(
        self,
        index: int,
        coordinator: "SystemCoordinator",
        config: ConfigEntry,
    ) -> None:
        super().__init__(index, coordinator)
        self.config = config

    @property
    def default_holiday_duration(self):
        return self.config.options.get(
            OPTION_DEFAULT_HOLIDAY_DURATION, DEFAULT_HOLIDAY_DURATION
        )

    @property
    def default_holiday_setpoint(self) -> float | None:
        # Only VRC700 controllers support a setpoint during holidays
        if not self.system.control_identifier.is_vrc700:
            return None
        return self.config.options.get(
            OPTION_DEFAULT_HOLIDAY_SETPOINT, DEFAULT_HOLIDAY_SETPOINT
        )

    @property
    def extra_state_attributes(self) -> typing.Mapping[str, typing.Any] | None:
        return {
            "holiday_ongoing": self.zone.general.holiday_ongoing
            if self.zone
            else False,
            "holiday_remaining_seconds": self.zone.general.holiday_remaining.total_seconds()
            if self.zone and self.zone.general.holiday_remaining
            else None,
            "holiday_start_date_time": self.holiday_start,
            "holiday_end_date_time": self.holiday_end,
        }

    @property
    def zone(self):
        return self.system.zones[0] if self.system.zones else None

    @property
    def holiday_start(self) -> datetime | None:
        return (
            self.zone.general.holiday_start_date_time
            if self.zone and self.zone.general.holiday_planned
            else None
        )

    @property
    def holiday_end(self) -> datetime | None:
        return (
            self.zone.general.holiday_end_date_time
            if self.zone and self.zone.general.holiday_planned
            else None
        )

    @property
    def holiday_remaining(self) -> timedelta | None:
        return self.zone.general.holiday_remaining if self.zone else None


class ManualCoolingEntity(SystemCoordinatorEntity):
    def __init__(
        self,
        index: int,
        coordinator: "SystemCoordinator",
        config: ConfigEntry,
    ) -> None:
        super().__init__(index, coordinator)
        self.config = config

    @property
    def default_manual_cooling_duration(self):
        return self.config.options.get(
            OPTION_DEFAULT_MANUAL_COOLING_DURATION, DEFAULT_MANUAL_COOLING_DURATION
        )

    @property
    def extra_state_attributes(self) -> typing.Mapping[str, typing.Any] | None:
        return {
            "manual_cooling_ongoing": self.system.manual_cooling_ongoing,
            "manual_cooling_remaining_seconds": self.system.manual_cooling_remaining.total_seconds()
            if self.system.manual_cooling_remaining
            else None,
            "manual_cooling_start_date_time": self.manual_cooling_start,
            "manual_cooling_end_date_time": self.manual_cooling_end,
            "manual_cooling_days_remaining": self.system.manual_cooling_days,
        }

    @property
    def manual_cooling_start(self) -> datetime | None:
        return self.system.manual_cooling_start_date

    @property
    def manual_cooling_end(self) -> datetime | None:
        return self.system.manual_cooling_end_date

    @property
    def manual_cooling_remaining(self) -> timedelta | None:
        return self.system.manual_cooling_remaining


def to_api_datetime(value: datetime | None, tz: tzinfo) -> datetime | None:
    """
    myPyllant appends "Z" to datetimes without converting them to UTC, so local times would be shifted
    by the UTC offset (i.e. holidays starting two hours late in CEST). Converts them to UTC before.
    Naive datetimes are interpreted in the timezone of the system.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=tz)
    return value.astimezone(timezone.utc)


def to_local_datetime(value: datetime | None, tz: tzinfo) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=tz)
    return value.astimezone(tz)


def add_local_days(value: datetime, days: float, tz: tzinfo) -> datetime:
    """
    Adds days in the timezone of the system, so the time of day stays the same across DST changes
    """
    return (value.astimezone(tz) + timedelta(days=days)).astimezone(timezone.utc)


async def set_holiday(
    api: MyPyllantAPI,
    system: System,
    start: datetime | None = None,
    end: datetime | None = None,
    setpoint: float | None = None,
    default_duration: float = DEFAULT_HOLIDAY_DURATION,
):
    """
    Sets holiday mode with start and end in UTC, defaulting to now and the default duration in days
    """
    start = to_api_datetime(start, system.timezone) or datetime.now(timezone.utc)
    end = to_api_datetime(end, system.timezone) or add_local_days(
        start, default_duration, system.timezone
    )
    return await api.set_holiday(system, start=start, end=end, setpoint=setpoint)


async def set_cooling_for_days(
    api: MyPyllantAPI,
    system: System,
    start: datetime | None = None,
    end: datetime | None = None,
    duration_days: int | None = None,
    default_duration: float = DEFAULT_HOLIDAY_DURATION,
):
    """
    Sets manual cooling with start and end in UTC, see set_holiday()

    VRC700 controllers only accept a duration in days, which is passed through
    """
    if system.control_identifier.is_vrc700:
        return await api.set_cooling_for_days(system, start, end, duration_days)
    if duration_days:
        if start or end:
            raise ValueError(
                "Start and end dates can't be used together with duration_days"
            )
        start = datetime.now(timezone.utc)
        end = add_local_days(start, duration_days, system.timezone)
    else:
        start = to_api_datetime(start, system.timezone) or datetime.now(timezone.utc)
        end = to_api_datetime(end, system.timezone) or add_local_days(
            start, default_duration, system.timezone
        )
    return await api.set_cooling_for_days(system, start=start, end=end)


def shorten_zone_name(zone_name: str) -> str:
    if zone_name.startswith("Zone "):
        return zone_name[5:]
    return zone_name


def is_quota_exceeded_exception(exc_info: BaseException | None) -> bool:
    """
    Returns True if the exception is a quota exceeded ClientResponseError
    """
    return (
        isinstance(exc_info, ClientResponseError)
        and 500 > exc_info.status >= 400
        and (
            exc_info.status == 429
            or "quota exceeded" in exc_info.message.lower()
            or "out of call volume quota" in exc_info.message.lower()
        )
    )


def extract_quota_duration(exc_info: BaseException | None) -> int | None:
    """
    Extracts the quota backoff time in seconds.

    Prefers the standard Retry-After response header (RFC 7231 §7.1.3) when
    present, then falls back to parsing the body text for the Vaillant-specific
    "Quota will be replenished in [d.]hh:mm:ss" message.
    """
    if not isinstance(exc_info, ClientResponseError) or not is_quota_exceeded_exception(
        exc_info
    ):
        return None

    # Prefer the Retry-After header when available
    retry_after = getattr(exc_info, "headers", None)
    if retry_after is not None:
        retry_after = retry_after.get("Retry-After")
    if retry_after is not None:
        try:
            return int(retry_after)
        except ValueError, TypeError:
            pass

    import re

    # The API formats the duration like a .NET TimeSpan: [d.]hh:mm:ss
    match = re.search(
        r"Quota will be replenished in (?:(\d+)\.)?(\d{1,2}):(\d{2}):(\d{2})",
        exc_info.message,
    )
    if match:
        days = int(match.group(1) or 0)
        hours = int(match.group(2))
        minutes = int(match.group(3))
        seconds = int(match.group(4))
        return days * 86400 + hours * 3600 + minutes * 60 + seconds
    return None


class RedactSecretsFilter(logging.Filter):
    """
    myPyllant logs the password, tokens and session cookies in its debug logs, which are attached to public issues
    """

    pattern = re.compile(
        r"(password|access_token|refresh_token|id_token|KEYCLOAK_IDENTITY|KEYCLOAK_SESSION|AUTH_SESSION_ID)"
        r"(['\"]?\s*[:=]\s*['\"]?)[^&;'\"\s,}]+"
    )

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = self.pattern.sub(r"\1\2***", message)
        if redacted != message:
            record.msg = redacted
            record.args = None
        return True


def is_transient_login_error(exc_info: BaseException) -> bool:
    """
    myPyllant raises LoginEndpointInvalid for every error response of the login page, including
    server errors during outages of the myVAILLANT API, which shouldn't require a reauthentication.
    A login page without login form (i.e. a maintenance page) raises AuthenticationFailed before
    any credentials were sent. A rejected ALTCHA solution says nothing about the credentials either.
    Neither does an error page: outages show "Invalid username or password" for valid credentials.
    """
    if isinstance(exc_info, AuthenticationFailed):
        return exc_info.reason in (
            AuthenticationFailedReason.NO_LOGIN_FORM,
            AuthenticationFailedReason.ALTCHA_FAILED,
            AuthenticationFailedReason.ERROR_PAGE,
        )
    cause = exc_info.__cause__
    return isinstance(cause, ClientResponseError) and (
        cause.status >= 500 or cause.status == 429
    )


def is_api_down_exception(exc_info: Exception) -> bool:
    """
    Returns True if the exception indicates that the myVAILLANT API is down
    """
    return isinstance(exc_info, CancelledError) or isinstance(exc_info, TimeoutError)


class DomesticHotWaterCoordinatorEntity(CoordinatorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self, system_index: int, dhw_index: int, coordinator: SystemCoordinator
    ) -> None:
        super().__init__(coordinator)
        self.system_index = system_index
        self.dhw_index = dhw_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def name_prefix(self) -> str:
        return f"{self.system.home.home_name or self.system.home.nomenclature} Domestic Hot Water {self.dhw_index}"

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_domestic_hot_water_{self.dhw_index}"

    @property
    def domestic_hot_water(self) -> DomesticHotWater:
        return self.system.domestic_hot_water[self.dhw_index]

    @property
    def device_info(self):
        return {
            "identifiers": {
                (
                    DOMAIN,
                    self.id_infix,
                )
            }
        }


class ZoneCoordinatorEntity(CoordinatorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self, system_index: int, zone_index: int, coordinator: SystemCoordinator
    ) -> None:
        super().__init__(coordinator)
        self.system_index = system_index
        self.zone_index = zone_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def zone(self) -> Zone:
        return self.system.zones[self.zone_index]

    @property
    def circuit_name_suffix(self) -> str:
        if self.zone.associated_circuit_index is None:
            return ""
        else:
            return f" (Circuit {self.zone.associated_circuit_index})"

    @property
    def name_prefix(self) -> str:
        return f"{self.system.home.home_name or self.system.home.nomenclature} Zone {shorten_zone_name(self.zone.name)}{self.circuit_name_suffix}"

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_zone_{self.zone.index}"

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.id_infix)},
            name=self.name_prefix,
            manufacturer=self.system.brand_name,
        )

    @property
    def available(self) -> bool:
        return bool(self.zone.is_active)


class AmbisenseCoordinatorEntity(CoordinatorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self,
        system_index: int,
        room_index: int,
        coordinator: SystemCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self.system_index = system_index
        self.room_index = room_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def room_or_none(self) -> AmbisenseRoom | None:
        return next(
            (r for r in self.system.ambisense_rooms if r.room_index == self.room_index),
            None,
        )

    @property
    def room(self) -> AmbisenseRoom:
        room = self.room_or_none
        if room is None:
            raise ValueError(
                f"Ambisense room {self.room_index} not found in system {self.system.id}"
            )
        return room

    @property
    def available(self) -> bool:
        return super().available and self.room_or_none is not None

    @property
    def name_prefix(self) -> str:
        room = self.room_or_none
        room_name = room.name if room is not None else f"Room {self.room_index}"
        return (
            f"{self.system.home.home_name or self.system.home.nomenclature} {room_name}"
        )

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_room_{self.room_index}"

    @property
    def device_info(self):
        return DeviceInfo(
            identifiers={(DOMAIN, self.id_infix)},
            name=self.name_prefix,
            manufacturer=self.system.brand_name,
        )

    @property
    def unique_id(self) -> str:
        return f"{DOMAIN}_{self.id_infix}_climate"


class AmbisenseDeviceCoordinatorEntity(AmbisenseCoordinatorEntity):
    def __init__(
        self,
        system_index: int,
        room_index: int,
        device: AmbisenseDevice,
        coordinator: SystemCoordinator,
    ) -> None:
        super().__init__(system_index, room_index, coordinator)
        # Only keep the stable identifier, the device is looked up in the
        # coordinator data so its state follows updates
        self.sgtin = device.sgtin

    @property
    def room_or_none(self) -> AmbisenseRoom | None:
        """
        The room currently containing the device

        room_index is the position of the room at setup time and is part of the unique ID,
        but it doesn't necessarily match AmbisenseRoom.room_index, so the room is looked up by device
        """
        return next(
            (
                r
                for r in self.system.ambisense_rooms
                if any(d.sgtin == self.sgtin for d in r.room_configuration.devices)
            ),
            None,
        )

    @property
    def device(self) -> AmbisenseDevice | None:
        room = self.room_or_none
        if room is None:
            return None
        return next(
            (d for d in room.room_configuration.devices if d.sgtin == self.sgtin),
            None,
        )

    @property
    def name_prefix(self) -> str:
        device = self.device
        device_name = device.name if device is not None else self.sgtin
        return f"{self.system.home.home_name or self.system.home.nomenclature} {device_name}"

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_room_{self.room_index}_device_{self.sgtin}"

    @property
    def unique_id_fragment(self) -> str:
        return f"{DOMAIN}_{self.id_infix}"


class CircuitEntity(CoordinatorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self,
        system_index: int,
        circuit_index: int,
        coordinator: SystemCoordinator,
    ):
        super().__init__(coordinator)
        self.system_index = system_index
        self.circuit_index = circuit_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def circuit(self) -> Circuit:
        return self.coordinator.data[self.system_index].circuits[self.circuit_index]

    @property
    def name_prefix(self) -> str:
        return f"{self.system.home.home_name or self.system.home.nomenclature} Circuit {self.circuit_index}"

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_circuit_{self.circuit.index}"

    @property
    def device_info(self) -> DeviceInfo | None:
        return DeviceInfo(
            identifiers={(DOMAIN, self.id_infix)},
            name=self.name_prefix,
            manufacturer=self.system.brand_name,
        )


class VentilationEntity(CoordinatorEntity):
    coordinator: SystemCoordinator

    def __init__(
        self,
        system_index: int,
        ventilation_index: int,
        coordinator: SystemCoordinator,
    ) -> None:
        super().__init__(coordinator)
        self.system_index = system_index
        self.ventilation_index = ventilation_index

    @property
    def system(self) -> System:
        return self.coordinator.data[self.system_index]

    @property
    def ventilation(self) -> Ventilation:
        return self.system.ventilation[self.ventilation_index]

    @property
    def id_infix(self) -> str:
        return f"{self.system.id}_ventilation_{self.ventilation_index}"

    @property
    def name_prefix(self) -> str:
        devices = [d for d in self.system.devices if d.type == "ventilation"]
        # Not every system lists the ventilation unit in its devices
        vname = (
            devices[self.ventilation_index].name_display
            if len(devices) > self.ventilation_index
            else str(self.ventilation_index)
        )
        return f"{self.system.home.home_name or self.system.home.nomenclature} Ventilation {vname}"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.id_infix)},
            name=self.name_prefix,
            manufacturer=self.system.brand_name,
        )
