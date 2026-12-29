from __future__ import annotations

import logging
from typing import Any

try:
    import probatio as vol  # Home Assistant >= 2026.12
except ImportError:
    import voluptuous as vol  # type: ignore[no-redef]
from aiohttp import ClientError
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.helpers import selector
from homeassistant.helpers.config_validation import positive_int
from myPyllant.api import (
    MyPyllantAPI,
)
from myPyllant.http_client import (
    AuthenticationFailed,
    AuthenticationFailedReason,
    LoginEndpointInvalid,
    RealmInvalid,
)
from myPyllant.const import (
    BRANDS,
    COUNTRIES,
    DEFAULT_BRAND,
    DEFAULT_QUICK_VETO_DURATION,
    DEFAULT_HOLIDAY_DURATION,
)
from . import OPTION_UPDATE_INTERVAL_DAILY
from .utils import is_transient_login_error

from .const import (
    DEFAULT_REFRESH_DELAY,
    DEFAULT_REFRESH_ENERGY_NIGHTLY,
    DEFAULT_TIME_PROGRAM_OVERWRITE,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
    OPTION_BRAND,
    OPTION_COUNTRY,
    OPTION_DEFAULT_QUICK_VETO_DURATION,
    OPTION_REFRESH_DELAY,
    OPTION_REFRESH_ENERGY_NIGHTLY,
    OPTION_FETCH_DATA_ACT,
    DEFAULT_FETCH_DATA_ACT,
    OPTION_DATA_ACT_NIGHTLY,
    DEFAULT_DATA_ACT_NIGHTLY,
    OPTION_ENERGY_SOURCE,
    DEFAULT_ENERGY_SOURCE,
    ENERGY_SOURCE_API,
    ENERGY_SOURCE_DATA_ACT,
    OPTION_TIME_PROGRAM_OVERWRITE,
    OPTION_UPDATE_INTERVAL,
    OPTION_DEFAULT_HOLIDAY_DURATION,
    OPTION_DEFAULT_HOLIDAY_SETPOINT,
    DEFAULT_HOLIDAY_SETPOINT,
    OPTION_FETCH_RTS,
    DEFAULT_FETCH_RTS,
    OPTION_FETCH_MPC,
    DEFAULT_FETCH_MPC,
    OPTION_FETCH_AMBISENSE_ROOMS,
    DEFAULT_FETCH_AMBISENSE_ROOMS,
    OPTION_FETCH_ENERGY_MANAGEMENT,
    DEFAULT_FETCH_ENERGY_MANAGEMENT,
    OPTION_FETCH_EEBUS,
    DEFAULT_FETCH_EEBUS,
    OPTION_DEFAULT_MANUAL_COOLING_DURATION,
    DEFAULT_MANUAL_COOLING_DURATION,
    OPTION_DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE,
    DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE,
    OPTION_FETCH_CONNECTION_STATUS,
    DEFAULT_FETCH_CONNECTION_STATUS,
    OPTION_FETCH_DTC,
    DEFAULT_FETCH_DTC,
    OPTION_FETCH_AMBISENSE_CAPABILITY,
    DEFAULT_FETCH_AMBISENSE_CAPABILITY,
)

_LOGGER = logging.getLogger(__name__)

# This is the schema that used to display the UI to the user. This simple
# schema has a single required host field, but it could include a number of fields
# such as username, password etc. See other components in the HA core code for
# further examples.
# Note the input displayed to the user will be translated. See the
# translations/<lang>.json file and strings.json. See here for further information:
# https://developers.home-assistant.io/docs/config_entries_config_flow_handler/#translations
# At the time of writing I found the translations created by the scaffold didn't
# quite work as documented and always gave me the "Lokalise key references" string
# (in square brackets), rather than the actual translated value. I did not attempt to
# figure this out or look further into it.

_COUNTRIES_OPTIONS = [
    selector.SelectOptionDict(value=k, label=v)
    for k, v in COUNTRIES[DEFAULT_BRAND].items()
]
_BRANDS_OPTIONS = [
    selector.SelectOptionDict(value=k, label=v) for k, v in BRANDS.items()
]

DATA_SCHEMA = vol.Schema(
    {
        vol.Required("username"): str,
        vol.Required("password"): str,
        vol.Required(
            OPTION_BRAND,
            default=DEFAULT_BRAND,
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_BRANDS_OPTIONS,
                mode=selector.SelectSelectorMode.LIST,
            ),
        ),
        vol.Optional(OPTION_COUNTRY): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=_COUNTRIES_OPTIONS,
                mode=selector.SelectSelectorMode.DROPDOWN,
            ),
        ),
    },
)

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(
            OPTION_UPDATE_INTERVAL,
            default=DEFAULT_UPDATE_INTERVAL,
        ): positive_int,
        vol.Optional(
            OPTION_UPDATE_INTERVAL_DAILY,
        ): positive_int,
        vol.Required(
            OPTION_REFRESH_ENERGY_NIGHTLY,
            default=DEFAULT_REFRESH_ENERGY_NIGHTLY,
        ): bool,
        vol.Required(
            OPTION_REFRESH_DELAY,
            default=DEFAULT_REFRESH_DELAY,
        ): positive_int,
        vol.Required(
            OPTION_DEFAULT_QUICK_VETO_DURATION,
            default=DEFAULT_QUICK_VETO_DURATION,
        ): positive_int,
        vol.Required(
            OPTION_DEFAULT_HOLIDAY_DURATION,
            default=DEFAULT_HOLIDAY_DURATION,
        ): positive_int,
        vol.Required(
            OPTION_DEFAULT_HOLIDAY_SETPOINT,
            default=DEFAULT_HOLIDAY_SETPOINT,
        ): vol.All(vol.Coerce(float), vol.Clamp(min=0, max=30)),
        vol.Required(
            OPTION_DEFAULT_MANUAL_COOLING_DURATION,
            default=DEFAULT_MANUAL_COOLING_DURATION,
        ): positive_int,
        vol.Required(
            OPTION_TIME_PROGRAM_OVERWRITE,
            default=DEFAULT_TIME_PROGRAM_OVERWRITE,
        ): bool,
        vol.Required(
            OPTION_DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE,
            default=DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE,
        ): vol.All(vol.Coerce(float), vol.Clamp(min=0, max=100)),
        vol.Required(
            OPTION_FETCH_RTS,
            default=DEFAULT_FETCH_RTS,
        ): bool,
        vol.Required(
            OPTION_FETCH_MPC,
            default=DEFAULT_FETCH_MPC,
        ): bool,
        vol.Required(
            OPTION_FETCH_CONNECTION_STATUS,
            default=DEFAULT_FETCH_CONNECTION_STATUS,
        ): bool,
        vol.Required(
            OPTION_FETCH_DTC,
            default=DEFAULT_FETCH_DTC,
        ): bool,
        vol.Required(
            OPTION_FETCH_AMBISENSE_CAPABILITY,
            default=DEFAULT_FETCH_AMBISENSE_CAPABILITY,
        ): bool,
        vol.Required(
            OPTION_FETCH_AMBISENSE_ROOMS,
            default=DEFAULT_FETCH_AMBISENSE_ROOMS,
        ): bool,
        vol.Required(
            OPTION_FETCH_ENERGY_MANAGEMENT,
            default=DEFAULT_FETCH_ENERGY_MANAGEMENT,
        ): bool,
        vol.Required(
            OPTION_FETCH_EEBUS,
            default=DEFAULT_FETCH_EEBUS,
        ): bool,
        vol.Required(
            OPTION_FETCH_DATA_ACT,
            default=DEFAULT_FETCH_DATA_ACT,
        ): bool,
        vol.Required(
            OPTION_DATA_ACT_NIGHTLY,
            default=DEFAULT_DATA_ACT_NIGHTLY,
        ): bool,
        vol.Required(
            OPTION_ENERGY_SOURCE,
            default=DEFAULT_ENERGY_SOURCE,
        ): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[
                    selector.SelectOptionDict(
                        value=ENERGY_SOURCE_API, label="myVAILLANT API"
                    ),
                    selector.SelectOptionDict(
                        value=ENERGY_SOURCE_DATA_ACT,
                        label="EU Data Act (previous day)",
                    ),
                ],
                mode=selector.SelectSelectorMode.LIST,
            ),
        ),
    }
)


async def validate_input(hass: HomeAssistant, data: dict) -> str:
    async with MyPyllantAPI(**data) as api:
        await api.login()
        return data["username"].lower()


class OptionsFlowHandler(config_entries.OptionsFlow):
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input.get(OPTION_UPDATE_INTERVAL_DAILY) and user_input.get(
                OPTION_REFRESH_ENERGY_NIGHTLY
            ):
                errors["base"] = "energy_refresh_conflict"
            elif not user_input.get(OPTION_FETCH_DATA_ACT) and (
                user_input.get(OPTION_DATA_ACT_NIGHTLY)
                or user_input.get(OPTION_ENERGY_SOURCE) == ENERGY_SOURCE_DATA_ACT
            ):
                errors["base"] = "data_act_required"
            else:
                return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )


# Form errors for the reasons Keycloak gives for rejecting a login, others are authentication_failed
AUTHENTICATION_FAILED_ERRORS = {
    AuthenticationFailedReason.INVALID_CREDENTIALS: "invalid_credentials",
    AuthenticationFailedReason.ALTCHA_FAILED: "altcha_failed",
    AuthenticationFailedReason.ACTION_REQUIRED: "action_required",
    AuthenticationFailedReason.REJECTED: "login_rejected",
    AuthenticationFailedReason.ERROR_PAGE: "login_rejected",
    # The login page is down for maintenance
    AuthenticationFailedReason.NO_LOGIN_FORM: "cannot_connect",
}


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):  # type: ignore
    VERSION = 1  # This needs to be changed if a migration is necessary

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> config_entries.OptionsFlow:
        """Create the options flow."""
        return OptionsFlowHandler()

    async def _validate_login(
        self, user_input: dict[str, Any]
    ) -> tuple[str | None, dict[str, str], dict[str, str]]:
        """
        Logs in and returns the username, or form errors and their description placeholders
        """
        try:
            return await validate_input(self.hass, user_input), {}, {}
        except AuthenticationFailed as e:
            error = AUTHENTICATION_FAILED_ERRORS.get(e.reason, "authentication_failed")
            return None, {"base": error}, {"detail": e.detail or ""}
        except LoginEndpointInvalid as e:
            if is_transient_login_error(e):
                return None, {"base": "cannot_connect"}, {}
            return None, {"country": "login_endpoint_invalid"}, {}
        except RealmInvalid:
            brand = user_input.get("brand", DEFAULT_BRAND)
            if user_input.get("country") and brand in COUNTRIES:
                return (
                    None,
                    {"country": "country_not_supported"},
                    {"countries": ", ".join(COUNTRIES[brand].values())},
                )
            return None, {"country": "realm_invalid"}, {}
        except ClientError, TimeoutError:
            return None, {"base": "cannot_connect"}, {}
        except Exception as e:  # pylint: disable=broad-except
            _LOGGER.exception("Unexpected exception", exc_info=e)
            return None, {"base": "unknown"}, {}

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if user_input is not None:
            username, errors, placeholders = await self._validate_login(user_input)
            if username:
                await self.async_set_unique_id(username)
                if any(
                    entry.unique_id == username
                    for entry in self._async_current_entries()
                ):
                    errors["base"] = "already_configured"
                else:
                    return self.async_create_entry(title=username, data=user_input)
            if "password" in user_input:
                del user_input["password"]

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(DATA_SCHEMA, user_input),
            errors=errors,
            description_placeholders=placeholders or None,
        )

    async def async_step_reauth(self, *args, **kwargs):
        """Perform reauthentication upon an API authentication error."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None):
        """Confirm reauthentication dialog."""
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            username, errors, placeholders = await self._validate_login(user_input)
            if username:
                if username != self._get_reauth_entry().unique_id:
                    # Changing the account is done with reconfigure
                    errors["base"] = "wrong_account"
                else:
                    return self.async_update_reload_and_abort(
                        self._get_reauth_entry(),
                        data_updates=user_input,
                    )
        else:
            config_entry = self.hass.config_entries.async_get_entry(
                self.context["entry_id"]
            )
            if config_entry is None:
                return self.async_abort(reason="unknown_entry")
            user_input = dict(config_entry.data)

        if "password" in user_input:
            del user_input["password"]

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=self.add_suggested_values_to_schema(DATA_SCHEMA, user_input),
            errors=errors,
            description_placeholders=placeholders or None,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None):
        """Handle a reconfiguration flow initialized by the user."""
        config_entry = self.hass.config_entries.async_get_entry(
            self.context["entry_id"]
        )
        if not config_entry:
            return self.async_abort(reason="entry_not_found")

        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}

        if user_input is not None:
            username, errors, placeholders = await self._validate_login(user_input)
            if username:
                if any(
                    entry.unique_id == username
                    and entry.entry_id != config_entry.entry_id
                    for entry in self._async_current_entries()
                ):
                    errors["base"] = "already_configured"
                else:
                    # The title and unique ID follow the account, if it was changed
                    return self.async_update_reload_and_abort(
                        config_entry,
                        unique_id=username,
                        title=username,
                        data_updates=user_input,
                    )
        else:
            user_input = dict(config_entry.data)

        if "password" in user_input:
            del user_input["password"]

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(DATA_SCHEMA, user_input),
            errors=errors,
            description_placeholders=placeholders or None,
        )
