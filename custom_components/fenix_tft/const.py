"""Constants for the fenix_tft custom component."""

# Sequence is used in a module-level Final[] annotation, which is eagerly
# introspectable (e.g. via __annotations__), so it can't move behind TYPE_CHECKING.
from collections.abc import Sequence  # noqa: TC003
from datetime import timedelta
from typing import Final

DOMAIN: Final[str] = "fenix_tft"
PLATFORMS: Final[Sequence[str]] = ("climate", "sensor")

POLLING_INTERVAL: Final[int] = 300  # Polling interval in seconds
OPTIMISTIC_UPDATE_DURATION: Final[int] = 10  # Optimistic update duration (seconds)

# Max concurrent energy consumption requests per refresh
MAX_CONCURRENT_ENERGY_REQUESTS: Final[int] = 5

# Hourly energy buckets fetched on each refresh. The cloud publishes a bucket
# about an hour after it ends and sometimes later, so a window much longer than
# that lets late buckets still be counted.
ENERGY_WINDOW: Final[timedelta] = timedelta(hours=48)

# The cloud stamps an hourly energy bucket of a TFT thermostat with the END of
# the hour it covers (compared against a grid meter, see issue #154): subtract
# this to get the start of the hour. WiFi Box buckets are stamped with the
# START of the hour (first bucket after the box came online), so no shift.
ENERGY_BUCKET_OFFSET: Final[timedelta] = timedelta(hours=1)
WIFI_BOX_DEVICE_TYPE: Final[str] = "P08681"

# Preset mode constants
PRESET_MODE_OFF: Final[int] = 0
PRESET_MODE_HOLIDAYS: Final[int] = 1
PRESET_MODE_PROGRAM: Final[int] = 2
PRESET_MODE_DEFROST: Final[int] = 4
PRESET_MODE_BOOST: Final[int] = 5
PRESET_MODE_MANUAL: Final[int] = 6

# Valid preset mode values (derived from constants)
VALID_PRESET_MODES: Final[set[int]] = {
    PRESET_MODE_OFF,
    PRESET_MODE_HOLIDAYS,
    PRESET_MODE_PROGRAM,
    PRESET_MODE_DEFROST,
    PRESET_MODE_BOOST,
    PRESET_MODE_MANUAL,
}

# Preset mode display names (user-facing)
PRESET_MODE_DISPLAY_NAMES: Final[dict[int, str]] = {
    PRESET_MODE_OFF: "Off",
    PRESET_MODE_HOLIDAYS: "Holidays",
    PRESET_MODE_PROGRAM: "Program",
    PRESET_MODE_DEFROST: "Defrost",
    PRESET_MODE_BOOST: "Boost",
    PRESET_MODE_MANUAL: "Manual",
}

# HVAC action constants
HVAC_ACTION_IDLE: Final[int] = 0
HVAC_ACTION_HEATING: Final[int] = 1
HVAC_ACTION_OFF: Final[int] = 2

# Holiday mode constants (H3 field values)
HOLIDAY_MODE_NONE: Final[int] = 0  # No holiday mode / default
HOLIDAY_MODE_OFF: Final[int] = 1  # Heating off during holiday
HOLIDAY_MODE_REDUCE: Final[int] = 2  # Eco/reduced mode during holiday
HOLIDAY_MODE_DEFROST: Final[int] = 5  # Defrost mode during holiday
HOLIDAY_MODE_SUNDAY: Final[int] = 8  # Sunday schedule during holiday

# Holiday mode names mapping
HOLIDAY_MODE_NAMES: Final[dict[int, str]] = {
    HOLIDAY_MODE_NONE: "none",
    HOLIDAY_MODE_OFF: "off",
    HOLIDAY_MODE_REDUCE: "reduce",
    HOLIDAY_MODE_DEFROST: "defrost",
    HOLIDAY_MODE_SUNDAY: "sunday",
}

# Holiday mode display names (user-facing)
HOLIDAY_MODE_DISPLAY_NAMES: Final[dict[int, str]] = {
    HOLIDAY_MODE_NONE: "None",
    HOLIDAY_MODE_OFF: "Off",
    HOLIDAY_MODE_REDUCE: "Reduce (Eco)",
    HOLIDAY_MODE_DEFROST: "Defrost",
    HOLIDAY_MODE_SUNDAY: "Sunday Schedule",
}

# Valid holiday modes for service (inverted, excluding "none")
# Maps string names to integer codes for API calls
VALID_HOLIDAY_MODES: Final[dict[str, int]] = {
    name: code for code, name in HOLIDAY_MODE_NAMES.items() if code != HOLIDAY_MODE_NONE
}

# Exception message for holiday mode lock
HOLIDAY_LOCKED_MSG: Final[str] = "Holiday schedule active; controls locked"

# Delay (seconds) to wait after holiday schedule changes before refresh
HOLIDAY_PROPAGATION_DELAY: Final[int] = 5

# Service names
SERVICE_SET_HOLIDAY_SCHEDULE: Final[str] = "set_holiday_schedule"
SERVICE_CANCEL_HOLIDAY_SCHEDULE: Final[str] = "cancel_holiday_schedule"
SERVICE_IMPORT_HISTORICAL_STATISTICS: Final[str] = "import_historical_statistics"

# Service field names
ATTR_START_DATE: Final[str] = "start_date"
ATTR_END_DATE: Final[str] = "end_date"
ATTR_MODE: Final[str] = "mode"
ATTR_DAYS_BACK: Final[str] = "days_back"
ATTR_IMPORT_ALL_HISTORY: Final[str] = "import_all_history"
ATTR_ENERGY_ENTITY: Final[str] = "energy_entity"

# Historical data import configuration
API_RATE_LIMIT_DELAY: Final[int] = 1  # Delay in seconds between API calls

# Temperature bounds for the thermostat
TEMP_MIN: Final[float] = 5.0  # Minimum settable temperature (°C)
TEMP_MAX: Final[float] = 35.0  # Maximum settable temperature (°C)
TEMP_STEP: Final[float] = 0.5  # Temperature adjustment step (°C)
TEMP_STEP_EPSILON: Final[float] = 1e-9  # Floating-point tolerance for step validation
