"""Constants for GausSolar."""

DOMAIN = "gaussolar"

# Global inputs (config entry data). See "Modelo de datos" in DECISIONES.md.
CONF_PRODUCTION_SENSORS = "production_sensors"
CONF_BATTERY_SENSOR = "battery_sensor"
CONF_BASE_LOAD_W = "base_load_w"

POWER_UNITS = ("W", "kW")
BATTERY_UNIT = "%"
MAX_BASE_LOAD_W = 100_000
