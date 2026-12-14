from __future__ import annotations

import json
import logging
from pathlib import Path
from datetime import datetime as dt, timedelta

try:
    import probatio as vol  # Home Assistant >= 2026.12
except ImportError:
    import voluptuous as vol  # type: ignore[no-redef]
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    SupportsResponse,
    ServiceCall,
    ServiceResponse,
)
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import selector
from homeassistant.helpers.event import async_track_time_change

from myPyllant import export, report
from myPyllant.data_act import DataActNotAvailable

from .recovery import SetupRecovery

from myPyllant.api import MyPyllantAPI
from myPyllant.const import DEFAULT_BRAND
from myPyllant.enums import DeviceDataBucketResolution
from myPyllant.http_client import (
    AuthenticationFailed,
    RealmInvalid,
    LoginEndpointInvalid,
)
from myPyllant.tests import generate_test_data
from .const import (
    DEFAULT_COUNTRY,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    OPTION_BRAND,
    OPTION_COUNTRY,
    OPTION_UPDATE_INTERVAL,
    SERVICE_GENERATE_TEST_DATA,
    SERVICE_EXPORT,
    SERVICE_REPORT,
    SERVICE_DATA_ACT_EXPORT,
    DATA_ACT_EXPORT_DIR,
    OPTION_UPDATE_INTERVAL_DAILY,
    DEFAULT_UPDATE_INTERVAL_DAILY,
    OPTION_REFRESH_ENERGY_NIGHTLY,
    DEFAULT_REFRESH_ENERGY_NIGHTLY,
)
from .coordinator import SystemCoordinator, DailyDataCoordinator
from .utils import RedactSecretsFilter, is_transient_login_error

_LOGGER = logging.getLogger(__name__)

_REDACT_SECRETS_FILTER = RedactSecretsFilter()
for _logger_name in ("myPyllant.api", "myPyllant.http_client"):
    logging.getLogger(_logger_name).addFilter(_REDACT_SECRETS_FILTER)

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.CALENDAR,
    Platform.CLIMATE,
    Platform.DATETIME,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.WATER_HEATER,
]

_DEVICE_DATA_BUCKET_RESOLUTION_OPTIONS = [
    selector.SelectOptionDict(value=v.value, label=v.value.title())
    for v in DeviceDataBucketResolution
]


async def async_migrate_entry(hass: HomeAssistant, config_entry: ConfigEntry):
    """Migrate old entry."""
    _LOGGER.debug("Migrating from version %s", config_entry.version)

    if config_entry.version == 1:
        """
        from homeassistant.helpers.entity_registry import async_migrate_entries, RegistryEntry
        from homeassistant.helpers.device_registry import async_entries_for_config_entry
        from homeassistant.core import callback

        devices = async_entries_for_config_entry(
            hass.data["device_registry"], config_entry.entry_id
        )

        @callback
        def update_unique_id(entity_entry: RegistryEntry):
            return {"new_unique_id": entity_entry.unique_id} # change entity_entry.unique_id

        await async_migrate_entries(hass, config_entry.entry_id, update_unique_id)
        config_entry.version = 2 # set to new version
        """

    _LOGGER.debug("Migration to version %s successful", config_entry.version)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the config entry after its options were changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    username: str = entry.data.get("username")  # type: ignore
    password: str = entry.data.get("password")  # type: ignore
    update_interval = entry.options.get(OPTION_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL)
    update_interval_daily = entry.options.get(
        OPTION_UPDATE_INTERVAL_DAILY, DEFAULT_UPDATE_INTERVAL_DAILY
    )
    refresh_energy_nightly = entry.options.get(
        OPTION_REFRESH_ENERGY_NIGHTLY, DEFAULT_REFRESH_ENERGY_NIGHTLY
    )
    country = entry.options.get(
        OPTION_COUNTRY, entry.data.get(OPTION_COUNTRY, DEFAULT_COUNTRY)
    )
    brand = entry.options.get(OPTION_BRAND, entry.data.get(OPTION_BRAND, DEFAULT_BRAND))

    hass.data.setdefault(DOMAIN, {})
    recovery = await SetupRecovery.async_get(hass, entry.entry_id)
    if next_attempt := recovery.next_setup_attempt():
        raise ConfigEntryNotReady(
            f"myVAILLANT API paused until {next_attempt.isoformat()}"
        )
    hass.data[DOMAIN][entry.entry_id] = {"recovery": recovery}

    _LOGGER.debug("Creating API and logging in with %s in realm %s", username, country)
    api = MyPyllantAPI(
        username=username, password=password, brand=brand, country=country
    )
    try:
        await api.login()
    except Exception as e:
        await api.aiohttp_session.close()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if isinstance(
            e, (AuthenticationFailed, LoginEndpointInvalid, RealmInvalid)
        ) and not is_transient_login_error(e):
            raise ConfigEntryAuthFailed from e
        delay = recovery.record_setup_failure()
        raise ConfigEntryNotReady(
            f"myVAILLANT login failed, next attempt in {delay}s"
        ) from e

    system_coordinator = SystemCoordinator(
        hass, api, entry, timedelta(seconds=update_interval)
    )
    _LOGGER.debug("Refreshing SystemCoordinator")
    await system_coordinator.async_refresh()
    if not system_coordinator.last_update_success:
        await api.aiohttp_session.close()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        delay = recovery.record_setup_failure()
        raise ConfigEntryNotReady(
            f"No myVAILLANT system data, next attempt in {delay}s"
        )
    recovery.record_setup_success()
    hass.data[DOMAIN][entry.entry_id]["system_coordinator"] = system_coordinator

    # Daily data coordinator is fetched once by default (to get all entities), but not updated on a regular basis
    # to prevent quota errors
    daily_data_coordinator = DailyDataCoordinator(
        hass,
        api,
        entry,
        timedelta(seconds=update_interval_daily) if update_interval_daily else None,
    )
    _LOGGER.debug("Refreshing DailyDataCoordinator")
    await daily_data_coordinator.async_refresh()
    hass.data[DOMAIN][entry.entry_id]["daily_data_coordinator"] = daily_data_coordinator

    if refresh_energy_nightly and not update_interval_daily:
        # Fetches energy data once per night, so the hourly statistics of the previous day are complete
        async def _refresh_daily_data(now: dt) -> None:
            await daily_data_coordinator.async_request_refresh()

        entry.async_on_unload(
            async_track_time_change(
                hass, _refresh_daily_data, hour=0, minute=30, second=0
            )
        )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Reload the entry when options change, so e.g. a new update_interval_daily
    # takes effect immediately instead of only after the next Home Assistant restart
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    async def handle_export(call: ServiceCall) -> ServiceResponse:
        _LOGGER.debug("Exporting data with params %s", call.data)
        return {
            "export": await export.main(
                user=username,
                password=password,
                brand=brand,
                country=country,
                data=call.data.get("data", False),
                resolution=call.data.get("resolution", DeviceDataBucketResolution.DAY),
                start=call.data.get("start"),
                end=call.data.get("end"),
            )
        }

    async def handle_generate_test_data(call: ServiceCall) -> ServiceResponse:
        return await generate_test_data.main(
            user=username,
            password=password,
            brand=brand,
            country=country,
            write_results=False,
        )

    async def handle_report(call: ServiceCall) -> ServiceResponse:
        return {
            f.file_name: f.file_content
            for f in await report.main(
                user=username,
                password=password,
                brand=brand,
                country=country,
                year=int(call.data.get("year", dt.now().year)),
                write_results=False,
            )
        }

    async def handle_data_act_export(call: ServiceCall) -> ServiceResponse:
        """Downloads the previous day's raw data from the EU Data Act portal into <config>/mypyllant/"""
        api = MyPyllantAPI(username, password, brand, country)
        try:
            data_act_export = await api.get_data_act_export()
        except (DataActNotAvailable, AuthenticationFailed) as e:
            raise HomeAssistantError(f"EU Data Act export failed: {e}") from e
        finally:
            await api.aiohttp_session.close()

        file_path = Path(
            hass.config.path(DATA_ACT_EXPORT_DIR, data_act_export.file_name)
        )

        def _write() -> None:
            file_path.parent.mkdir(exist_ok=True)
            with file_path.open("w") as fh:
                json.dump(data_act_export.to_dict(), fh)

        await hass.async_add_executor_job(_write)
        response: dict = {
            "file": str(file_path),
            "system_ids": data_act_export.system_ids,
            "start": data_act_export.start,
            "end": data_act_export.end,
            "topics": data_act_export.topics,
        }
        if call.data.get("include_records", False):
            response["records"] = data_act_export.to_dict()["records"]
        return response

    hass.services.async_register(
        DOMAIN,
        SERVICE_EXPORT,
        handle_export,
        schema=vol.Schema(
            {
                vol.Optional("data"): bool,
                vol.Optional("resolution"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=_DEVICE_DATA_BUCKET_RESOLUTION_OPTIONS,
                        mode=selector.SelectSelectorMode.LIST,
                    ),
                ),
                vol.Optional("start"): vol.Coerce(dt.fromisoformat),
                vol.Optional("end"): vol.Coerce(dt.fromisoformat),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_GENERATE_TEST_DATA,
        handle_generate_test_data,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REPORT,
        handle_report,
        schema=vol.Schema(
            {
                vol.Required("year", default=dt.now().year): vol.Coerce(int),
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DATA_ACT_EXPORT,
        handle_data_act_export,
        schema=vol.Schema(
            {
                vol.Optional("include_records", default=False): bool,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Remove the stored quota and backoff state with the config entry."""
    await SetupRecovery.async_remove(hass, entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await hass.data[DOMAIN][entry.entry_id][
            "system_coordinator"
        ].api.aiohttp_session.close()
        await hass.data[DOMAIN][entry.entry_id][
            "daily_data_coordinator"
        ].api.aiohttp_session.close()
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok
