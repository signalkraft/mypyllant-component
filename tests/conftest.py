import inspect
import logging
import os
from datetime import timedelta
from unittest import mock
from unittest.mock import Mock

import aiohttp
import pytest

from custom_components.mypyllant.coordinator import (
    SystemCoordinator,
    DailyDataCoordinator,
)
from myPyllant.api import MyPyllantAPI
from myPyllant.const import DEFAULT_BRAND
from myPyllant.models import Circuit, DomesticHotWater, System, Zone
from myPyllant.tests.utils import _mocked_api, _mypyllant_aioresponses
from polyfactory.factories import DataclassFactory

from custom_components.mypyllant.const import (
    DEFAULT_COUNTRY,
    DOMAIN,
    OPTION_BRAND,
    OPTION_COUNTRY,
    OPTION_REFRESH_DELAY,
    OPTION_UPDATE_INTERVAL,
    OPTION_FETCH_RTS,
    OPTION_FETCH_AMBISENSE_CAPABILITY,
    OPTION_FETCH_AMBISENSE_ROOMS,
    OPTION_FETCH_ENERGY_MANAGEMENT,
    OPTION_FETCH_EEBUS,
    OPTION_FETCH_MPC,
    OPTION_FETCH_CONNECTION_STATUS,
    OPTION_FETCH_DTC,
)

TEST_OPTIONS = {
    OPTION_COUNTRY: DEFAULT_COUNTRY,
    OPTION_BRAND: DEFAULT_BRAND,
    OPTION_REFRESH_DELAY: 0,
    OPTION_UPDATE_INTERVAL: 1,
    OPTION_FETCH_RTS: True,
    OPTION_FETCH_MPC: True,
    OPTION_FETCH_CONNECTION_STATUS: True,
    OPTION_FETCH_DTC: True,
    OPTION_FETCH_AMBISENSE_CAPABILITY: True,
    OPTION_FETCH_AMBISENSE_ROOMS: True,
    OPTION_FETCH_ENERGY_MANAGEMENT: True,
    OPTION_FETCH_EEBUS: True,
}

# TODO: remove after https://github.com/pnuckowski/aioresponses/issues/289 is closed
# aiohttp 3.14 added a required keyword-only ``stream_writer`` argument to
# ``ClientResponse.__init__``. aioresponses (<=0.7.8) builds mocked responses
# without it, so every mocked request raises ``TypeError: ... missing 1
# required keyword-only argument: 'stream_writer'``. aiohttp only reads
# ``stream_writer.output_size``, so a ``Mock(output_size=0)`` suffices.
#
# This mirrors the upstream fix (aioresponses#288, tracking aioresponses#289).
# The signature guard makes it a no-op on aiohttp < 3.14 and once aioresponses
# ships a release that supplies the argument itself; remove this shim then.
_response_init = aiohttp.ClientResponse.__init__
if "stream_writer" in inspect.signature(_response_init).parameters:

    def _patched_response_init(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        kwargs.setdefault("stream_writer", Mock(output_size=0))
        _response_init(self, *args, **kwargs)

    aiohttp.ClientResponse.__init__ = _patched_response_init  # type: ignore[method-assign]


class AsyncMock(mock.MagicMock):
    async def __call__(self, *args, **kwargs):
        return super().__call__(*args, **kwargs)


@pytest.fixture(scope="session", autouse=True)
def asyncio_sleep_mock():
    """
    Disable sleep in asyncio to avoid delays in test execution
    """
    with mock.patch(
        "asyncio.sleep",
        new_callable=AsyncMock,
    ) as _fixture:
        yield _fixture


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations in all tests."""
    yield


class _HADeprecationHandler(logging.Handler):
    """Collects HA deprecation reports that point at this integration."""

    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if message.startswith(f"Detected that custom integration '{DOMAIN}' ") or (
            message.startswith("The deprecated ") and f" from {DOMAIN}." in message
        ):
            self.messages.append(message)


@pytest.fixture(autouse=True)
def fail_on_ha_deprecations():
    """
    Fail tests when HA logs a deprecation for this integration.

    HA only logs these (helpers.frame / helpers.deprecation) instead of raising.
    Enabled with FAIL_ON_HA_DEPRECATIONS=1, used by the scheduled tests
    against the latest HA releases.
    """
    if os.environ.get("FAIL_ON_HA_DEPRECATIONS") != "1":
        yield
        return
    handler = _HADeprecationHandler()
    logging.getLogger().addHandler(handler)
    try:
        yield
    finally:
        logging.getLogger().removeHandler(handler)
    if handler.messages:
        pytest.fail(
            "Home Assistant deprecations:\n" + "\n".join(handler.messages),
            pytrace=False,
        )


class SystemFactory(DataclassFactory):
    __model__ = System


class ZoneFactory(DataclassFactory):
    __model__ = Zone


class CircuitFactory(DataclassFactory):
    __model__ = Circuit


class DomesticHotWaterFactory(DataclassFactory):
    __model__ = DomesticHotWater


@pytest.fixture
def mypyllant_aioresponses():
    return _mypyllant_aioresponses()


@pytest.fixture
async def mocked_api() -> MyPyllantAPI:
    return await _mocked_api()


@pytest.fixture
async def system_coordinator_mock(hass, mocked_api) -> SystemCoordinator:
    with mock.patch(
        "homeassistant.config_entries.ConfigEntry",
        new_callable=mock.PropertyMock,
        return_value="mockid",
    ) as entry:
        entry.options = TEST_OPTIONS
        hass.data = {DOMAIN: {entry.entry_id: {}}}
        return SystemCoordinator(hass, mocked_api, entry, update_interval=None)


@pytest.fixture
async def daily_data_coordinator_mock(hass, mocked_api) -> DailyDataCoordinator:
    with mock.patch(
        "homeassistant.config_entries.ConfigEntry",
        new_callable=mock.PropertyMock,
        return_value="mockid",
    ) as entry:
        hass.data = {
            DOMAIN: {
                entry.entry_id: {},
            }
        }
        system_coordinator = SystemCoordinator(
            hass, mocked_api, entry, update_interval=None
        )
        hass.data[DOMAIN][entry.entry_id]["system_coordinator"] = system_coordinator
        return DailyDataCoordinator(hass, mocked_api, entry, timedelta(seconds=10))
