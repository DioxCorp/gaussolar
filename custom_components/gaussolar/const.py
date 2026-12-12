"""Constants for GausSolar."""

DOMAIN = "gaussolar"

# Global inputs (config entry data). See "Modelo de datos" in DECISIONES.md.
CONF_PRODUCTION_SENSORS = "production_sensors"
CONF_BATTERY_SENSOR = "battery_sensor"
CONF_BASE_LOAD_W = "base_load_w"

POWER_UNITS = ("W", "kW")
BATTERY_UNIT = "%"
TEMPERATURE_UNIT = "°C"
MAX_BASE_LOAD_W = 100_000

# Consumers ("consumidores") are config subentries of this type.
SUBENTRY_CONSUMER = "consumer"

CONF_NAME = "name"
CONF_AREA = "area"
CONF_KIND = "kind"
CONF_SWITCH = "switch"
CONF_POWER_SENSOR = "power_sensor"
CONF_NOMINAL_POWER_W = "nominal_power_w"
CONF_PURPOSE = "purpose"
CONF_CUTOFF_PCT = "cutoff_pct"
CONF_ROOM_TEMP_SENSOR = "room_temp_sensor"
CONF_MAX_ROOM_TEMP_C = "max_room_temp_c"
CONF_INTERNAL_TEMP_SENSOR = "internal_temp_sensor"
CONF_TEMPER_TARGET_C = "temper_target_c"

# Air conditioners come in a later phase.
KINDS = ("water_heater", "radiator", "storage_heater")
PURPOSE_CHARGE = "charge"
PURPOSE_TEMPER = "temper"
PURPOSES = (PURPOSE_CHARGE, PURPOSE_TEMPER)
TEMPER_TARGETS_C = (30, 60, 90, 125)

DEFAULT_CUTOFF_PCT = 10
DEFAULT_MAX_ROOM_TEMP_C = 23
MAX_NOMINAL_POWER_W = 20_000
