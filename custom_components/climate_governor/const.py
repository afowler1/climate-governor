"""Constants for Climate Governor."""

from __future__ import annotations

DOMAIN = "climate_governor"
PLATFORMS = ["number", "sensor", "switch"]

SUBENTRY_ROOM = "room"

# Hub (config entry) options
CONF_EXPORT_SENSOR = "export_sensor"
CONF_RESERVE_W = "reserve_w"
CONF_SMOOTHING_MINUTES = "smoothing_minutes"

DEFAULT_RESERVE_W = 200
DEFAULT_SMOOTHING_MINUTES = 5

# Room (subentry) basics
CONF_NAME = "name"
CONF_CLIMATE = "climate_entity"
CONF_TEMP_SENSOR = "temperature_sensor"
CONF_SLEEP_TIMER = "sleep_timer"
CONF_ALLOW_HEAT = "allow_heat"
CONF_ALLOW_COOL = "allow_cool"
CONF_FAN_MODE = "fan_mode"
CONF_MIN_SET = "min_set"
CONF_MAX_SET = "max_set"
CONF_MIN_ON = "min_on_minutes"
CONF_MIN_OFF = "min_off_minutes"
CONF_MAX_SENSOR_AGE = "max_sensor_age_minutes"

DEFAULT_MIN_ON = 5
DEFAULT_MIN_OFF = 5
DEFAULT_MAX_SENSOR_AGE = 180

# Profile keys are prefixed with the profile name
PROFILE_OVERNIGHT = "overnight"
PROFILE_SOLAR = "solar"

CONF_ENABLED = "enabled"
CONF_WINDOW_START = "window_start"
CONF_WINDOW_END = "window_end"
CONF_COOL_ABOVE = "cool_above"
CONF_HEAT_BELOW = "heat_below"
CONF_SWING = "swing"
CONF_PUSH = "push"
CONF_PROFILE_HEAT = "allow_heat"
CONF_EST_LOAD_W = "est_load_w"
CONF_PRIORITY = "priority"

PROFILES = (PROFILE_OVERNIGHT, PROFILE_SOLAR)
SIDES = (CONF_COOL_ABOVE, CONF_HEAT_BELOW)
# Room settings that can be changed from a dashboard without reloading.
LIVE_KEYS = frozenset(f"{profile}_{side}" for profile in PROFILES for side in SIDES)

# Keys from before the per-side thresholds (config entry minor version 1)
LEGACY_DEFAULT_TARGET = "default_target"
LEGACY_START_MARGIN = "start_margin"
LEGACY_STOP_MARGIN = "stop_margin"
LEGACY_OVERDRIVE = "overdrive"
LEGACY_TARGET_OFFSET = "target_offset"

# Status sensor states
STATUS_DISABLED = "disabled"
STATUS_SLEEP = "sleep"
STATUS_IDLE = "idle"
STATUS_HEATING = "heating"
STATUS_COOLING = "cooling"
STATUS_WAITING = "waiting"
STATUSES = [
    STATUS_DISABLED,
    STATUS_SLEEP,
    STATUS_IDLE,
    STATUS_HEATING,
    STATUS_COOLING,
    STATUS_WAITING,
]

EVALUATE_INTERVAL_SECONDS = 60

# Used when a room has no stored threshold for a profile side
DEFAULT_COOL_ABOVE = 28.0
DEFAULT_HEAT_BELOW = 18.0
THRESHOLD_MIN = 10.0
THRESHOLD_MAX = 35.0
THRESHOLD_STEP = 0.5
