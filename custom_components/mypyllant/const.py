from myPyllant.enums import ZoneOperatingType

DOMAIN = "mypyllant"
OPTION_UPDATE_INTERVAL = "update_interval"
OPTION_UPDATE_INTERVAL_DAILY = "update_interval_daily"
OPTION_REFRESH_ENERGY_NIGHTLY = "refresh_energy_nightly"
OPTION_REFRESH_DELAY = "refresh_delay"
OPTION_DEFAULT_QUICK_VETO_DURATION = "quick_veto_duration"
OPTION_DEFAULT_HOLIDAY_DURATION = "holiday_duration"
OPTION_DEFAULT_MANUAL_COOLING_DURATION = "manual_cooling_duration"
OPTION_DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE = (
    "dhw_legionella_protection_temperature"
)
OPTION_COUNTRY = "country"
OPTION_BRAND = "brand"
OPTION_TIME_PROGRAM_OVERWRITE = "time_program_overwrite"
OPTION_DEFAULT_HOLIDAY_SETPOINT = "default_holiday_setpoint"
OPTION_FETCH_RTS = "fetch_rts"
OPTION_FETCH_MPC = "fetch_mpc"
OPTION_FETCH_CONNECTION_STATUS = "fetch_connection_status"
OPTION_FETCH_DTC = "fetch_dtc"
OPTION_FETCH_AMBISENSE_ROOMS = "fetch_ambisense_rooms"
OPTION_FETCH_ENERGY_MANAGEMENT = "fetch_energy_management"
OPTION_FETCH_EEBUS = "fetch_eebus"
OPTION_FETCH_AMBISENSE_CAPABILITY = "fetch_ambisense_capability"
OPTION_FETCH_DATA_ACT = "fetch_data_act"
OPTION_DATA_ACT_NIGHTLY = "data_act_nightly"
OPTION_ENERGY_SOURCE = "energy_source"
ENERGY_SOURCE_API = "api"
ENERGY_SOURCE_DATA_ACT = "data_act"
DEFAULT_UPDATE_INTERVAL = 30 * 60  # in seconds
DEFAULT_UPDATE_INTERVAL_DAILY = None  # Optional, in seconds
DEFAULT_REFRESH_ENERGY_NIGHTLY = False
DEFAULT_FETCH_DATA_ACT = False
DEFAULT_DATA_ACT_NIGHTLY = False
DEFAULT_ENERGY_SOURCE = ENERGY_SOURCE_API
DEFAULT_REFRESH_DELAY = 5  # in seconds
DEFAULT_MANUAL_COOLING_DURATION = 30  # in days
DEFAULT_COUNTRY = "germany"
DEFAULT_TIME_PROGRAM_OVERWRITE = False
DEFAULT_HOLIDAY_SETPOINT = 10.0  # in °C
DEFAULT_FETCH_RTS = False
DEFAULT_FETCH_MPC = False
DEFAULT_FETCH_CONNECTION_STATUS = False
DEFAULT_FETCH_DTC = False
DEFAULT_FETCH_EEBUS = False
DEFAULT_FETCH_AMBISENSE_ROOMS = False
DEFAULT_FETCH_ENERGY_MANAGEMENT = False
DEFAULT_FETCH_AMBISENSE_CAPABILITY = False
DEFAULT_MANUAL_SETPOINT_TYPE = ZoneOperatingType.HEATING
DEFAULT_DHW_LEGIONELLA_PROTECTION_TEMPERATURE = 70.0
QUOTA_PAUSE_INTERVAL = 3 * 3600  # in seconds
API_DOWN_PAUSE_INTERVAL = 15 * 60  # in seconds
# Energy statistics: how far back the daily coordinator fills gaps in hourly data
# (e.g. after quota pauses or outages), and the API limit per HOUR request.
STATISTICS_BACKFILL_MAX_DAYS = 7
STATISTICS_HOUR_REQUEST_MAX_DAYS = 2  # API allows 3 days, 2 leaves room for DST
# How far back DataSensor looks for the last published sum before a data window.
STATISTICS_BASELINE_MAX_LOOKBACK_DAYS = 3650
HVAC_MODE_COOLING_FOR_DAYS = "COOLING_FOR_DAYS"
DHW_LEGIONELLA_PROTECTION_DATETIME = "dhw_legionella_protection_datetime"

SERVICE_SET_QUICK_VETO = "set_quick_veto"
SERVICE_SET_MANUAL_MODE_SETPOINT = "set_manual_mode_setpoint"
SERVICE_SET_TIME_CONTROLLED_COOLING_SETPOINT = "set_time_controlled_cooling_setpoint"
SERVICE_CANCEL_QUICK_VETO = "cancel_quick_veto"
SERVICE_SET_HOLIDAY = "set_holiday"
SERVICE_CANCEL_HOLIDAY = "cancel_holiday"
SERVICE_SET_COOLING_FOR_DAYS = "set_cooling_for_days"
SERVICE_CANCEL_COOLING_FOR_DAYS = "cancel_cooling_for_days"
SERVICE_SET_VENTILATION_BOOST = "set_ventilation_boost"
SERVICE_CANCEL_VENTILATION_BOOST = "cancel_ventilation_boost"
SERVICE_SET_TIME_PROGRAM = "set_time_program"
SERVICE_SET_ZONE_TIME_PROGRAM = "set_zone_time_program"
SERVICE_SET_ZONE_OPERATING_MODE = "set_zone_operating_mode"
SERVICE_SET_ZONE_TIME_PROGRAM_TEMPERATURE = "set_zone_time_program_temperature"
SERVICE_SET_DHW_TIME_PROGRAM = "set_dhw_time_program"
SERVICE_SET_DHW_CIRCULATION_TIME_PROGRAM = "set_dhw_circulation_time_program"
SERVICE_SET_VENTILATION_FAN_STAGE = "set_ventilation_fan_stage"
SERVICE_EXPORT = "export"
SERVICE_GENERATE_TEST_DATA = "generate_test_data"
SERVICE_REPORT = "report"
SERVICE_DATA_ACT_EXPORT = "data_act_export"
DATA_ACT_EXPORT_DIR = "mypyllant"
# Raw exports kept in DATA_ACT_EXPORT_DIR, ~20 MB each
DATA_ACT_KEEP_EXPORTS = 7
# Local hour of the nightly export, the minute is spread per config entry
DATA_ACT_NIGHTLY_HOUR = 4

WEEKDAYS_TO_RFC5545 = {
    "monday": "MO",
    "tuesday": "TU",
    "wednesday": "WE",
    "thursday": "TH",
    "friday": "FR",
    "saturday": "SA",
    "sunday": "SU",
}
RFC5545_TO_WEEKDAYS = {v: k for k, v in WEEKDAYS_TO_RFC5545.items()}
