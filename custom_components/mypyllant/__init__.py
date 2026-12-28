from __future__ import annotations

import logging
from datetime import datetime as dt, timedelta

try:
    import probatio as vol  # Home Assistant >= 2026.12
except ImportError:
    import voluptuous as vol  # type: ignore[no-redef]
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from aiohttp import ClientError
from homeassistant.core import (
    HomeAssistant,
    callback,
    SupportsResponse,
    ServiceCall,
    ServiceResponse,
)
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import device_registry as dr, entity_registry as er, selector
from homeassistant.helpers.event import async_track_time_change

from myPyllant import export, report
from myPyllant.data_act import DataActNotAvailable

from .recovery import SYSTEM_COORDINATOR, SetupRecovery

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
    DATA_ACT_NIGHTLY_HOUR,
    OPTION_FETCH_DATA_ACT,
    DEFAULT_FETCH_DATA_ACT,
    OPTION_DATA_ACT_NIGHTLY,
    DEFAULT_DATA_ACT_NIGHTLY,
    OPTION_ENERGY_SOURCE,
    DEFAULT_ENERGY_SOURCE,
    ENERGY_SOURCE_DATA_ACT,
    OPTION_UPDATE_INTERVAL_DAILY,
    DEFAULT_UPDATE_INTERVAL_DAILY,
    OPTION_REFRESH_ENERGY_NIGHTLY,
    DEFAULT_REFRESH_ENERGY_NIGHTLY,
)
from .coordinator import SystemCoordinator, DailyDataCoordinator
from .data_act import (
    DataActCoordinator,
    async_import_series_statistics,
    export_dir,
    nightly_minute,
    store_export,
)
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
    fetch_data_act = entry.options.get(OPTION_FETCH_DATA_ACT, DEFAULT_FETCH_DATA_ACT)
    data_act_nightly = entry.options.get(
        OPTION_DATA_ACT_NIGHTLY, DEFAULT_DATA_ACT_NIGHTLY
    )
    energy_source = entry.options.get(OPTION_ENERGY_SOURCE, DEFAULT_ENERGY_SOURCE)
    country = entry.options.get(
        OPTION_COUNTRY, entry.data.get(OPTION_COUNTRY, DEFAULT_COUNTRY)
    )
    brand = entry.options.get(OPTION_BRAND, entry.data.get(OPTION_BRAND, DEFAULT_BRAND))

    hass.data.setdefault(DOMAIN, {})
    recovery = await SetupRecovery.async_get(hass, entry.entry_id)
    if next_attempt := recovery.next_setup_attempt():
        if next_attempt == recovery.blocked_until(SYSTEM_COORDINATOR):
            raise ConfigEntryNotReady(
                f"myVAILLANT API paused until {next_attempt.isoformat()}"
            )
        # See https://github.com/signalkraft/mypyllant-component/issues/562
        raise ConfigEntryNotReady(
            "Last myVAILLANT login or setup failed, "
            f"next attempt at {next_attempt.isoformat()}"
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
            raise ConfigEntryAuthFailed(
                f"Could not log in to myVAILLANT as {username}: {e}"
            ) from e
        delay = recovery.record_setup_failure()
        raise ConfigEntryNotReady(
            f"myVAILLANT login failed ({e.__cause__ or e}), next attempt in {delay}s"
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

    data_act_coordinator: DataActCoordinator | None = None
    if fetch_data_act:
        # Loaded before the daily data, which can use it as energy source
        data_act_coordinator = DataActCoordinator(hass, api, entry)
        await data_act_coordinator.async_load_stored()
        hass.data[DOMAIN][entry.entry_id]["data_act_coordinator"] = data_act_coordinator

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

    if data_act_coordinator is not None:
        _setup_data_act(
            hass,
            entry,
            data_act_coordinator,
            system_coordinator,
            daily_data_coordinator,
            nightly=data_act_nightly,
            energy_source=energy_source,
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
        """
        Downloads the previous day's raw data from the EU Data Act portal into <config>/mypyllant/

        With EU Data Act sensors enabled, they're updated as well
        """
        coordinator: DataActCoordinator | None = hass.data[DOMAIN][entry.entry_id].get(
            "data_act_coordinator"
        )
        try:
            if coordinator is not None:
                data_act_export, file_path = await coordinator.async_fetch()
            else:
                data_act_export = await api.get_data_act_export()
                file_path = await hass.async_add_executor_job(
                    store_export, export_dir(hass), data_act_export
                )
        except (DataActNotAvailable, AuthenticationFailed, ClientError) as e:
            raise HomeAssistantError(f"EU Data Act export failed: {e}") from e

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


def _setup_data_act(
    hass: HomeAssistant,
    entry: ConfigEntry,
    data_act_coordinator: DataActCoordinator,
    system_coordinator: SystemCoordinator,
    daily_data_coordinator: DailyDataCoordinator,
    nightly: bool,
    energy_source: str,
) -> None:
    @callback
    def _on_data_act_update() -> None:
        async_import_series_statistics(
            hass, data_act_coordinator.data, system_coordinator
        )
        if energy_source == ENERGY_SOURCE_DATA_ACT:
            entry.async_create_background_task(
                hass,
                daily_data_coordinator.async_request_refresh(),
                "mypyllant_data_act_energy_refresh",
            )

    entry.async_on_unload(data_act_coordinator.async_add_listener(_on_data_act_update))
    # Statistics of the stored export, they're overwritten with the same values if already imported
    async_import_series_statistics(hass, data_act_coordinator.data, system_coordinator)

    async def _fetch(now: dt | None = None) -> None:
        try:
            await data_act_coordinator.async_fetch()
        except Exception:  # noqa: BLE001
            _LOGGER.warning("Could not download the EU Data Act export", exc_info=True)

    if nightly:
        # Users who want a different schedule call mypyllant.data_act_export in an automation
        entry.async_on_unload(
            async_track_time_change(
                hass,
                _fetch,
                hour=DATA_ACT_NIGHTLY_HOUR,
                minute=nightly_minute(entry.entry_id),
                second=0,
            )
        )
    if data_act_coordinator.data is None:
        # First export right after enabling, instead of waiting for the night or a service call
        entry.async_create_background_task(
            hass, _fetch(), "mypyllant_data_act_first_export"
        )


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow deleting devices that are no longer provided, e.g. removed thermostats"""
    entity_registry = er.async_get(hass)
    for entity in er.async_entries_for_device(
        entity_registry, device_entry.id, include_disabled_entities=True
    ):
        if entity.config_entry_id != entry.entry_id:
            continue
        state = hass.states.get(entity.entity_id)
        if state is not None and not state.attributes.get("restored"):
            return False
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
