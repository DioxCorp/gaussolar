"""Constants for GausSolar."""

DOMAIN = "gaussolar"

# Global inputs (config entry data). See "Modelo de datos" in DECISIONES.md.
CONF_PRODUCTION_SENSORS = "production_sensors"
CONF_BATTERY_SENSOR = "battery_sensor"
CONF_BASE_LOAD_W = "base_load_w"
# Optional weather entity: with bad weather today and tomorrow the cycle
# reset keeps the loads the user forced.
CONF_WEATHER_ENTITY = "weather_entity"
# Optional grid meter: power drawn from the grid (W, negative when sending
# to it), checked against the contracted power (Settings).
CONF_GRID_SENSOR = "grid_sensor"
# Optional: power sent to the grid, for meters that give drawn and sent
# power apart (both positive); the grid power is then drawn - sent.
CONF_GRID_EXPORT_SENSOR = "grid_export_sensor"
# Take production, grid and battery sensors from the Energy dashboard
# (read again whenever it changes) instead of choosing them here.
CONF_ENERGY_DASHBOARD = "energy_dashboard"
CONF_USE_ENERGY = "use_energy_dashboard"
# Price-based control source (optional): cheap grid window, price peak stop
# and the time of the next cycle reset, as Home Assistant entities.
CONF_CHEAP_GRID_ENTITY = "cheap_grid_entity"
CONF_STOP_LOADS_ENTITY = "stop_loads_entity"
CONF_RESET_ENTITY = "cycle_reset_entity"
# Circuits ("circuitos") are config subentries of type SUBENTRY_CIRCUIT: a
# meter (a clamp) on a line that feeds several consumers, with the current
# its breaker allows. A consumer stores the id of the circuit it hangs from.
SUBENTRY_CIRCUIT = "circuit"
CONF_CIRCUIT = "circuit"
CONF_CIRCUIT_SENSOR = "sensor"
CONF_LIMIT_A = "limit_a"
MAX_CIRCUIT_A = 250
CURRENT_UNITS = ("A", "mA")
# translation_key of the entities a control source integration publishes;
# found in the entity registry to prefill the form.
CONTROL_SOURCE_KEYS = {
    "cheap_grid_loads": CONF_CHEAP_GRID_ENTITY,
    "stop_loads": CONF_STOP_LOADS_ENTITY,
    "next_cycle_reset": CONF_RESET_ENTITY,
}

POWER_UNITS = ("W", "kW")
BATTERY_UNIT = "%"
TEMPERATURE_UNIT = "°C"
MAX_BASE_LOAD_W = 100_000

# Consumers ("consumidores") are config subentries of this type.
SUBENTRY_CONSUMER = "consumer"

CONF_NAME = "name"
CONF_AREA = "area"
CONF_KIND = "kind"
CONF_DEVICE = "device_id"
CONF_SWITCH = "switch"
CONF_POWER_SENSOR = "power_sensor"
CONF_NOMINAL_POWER_W = "nominal_power_w"
CONF_CUTOFF_PCT = "cutoff_pct"
CONF_ROOM_TEMP_SENSOR = "room_temp_sensor"
CONF_MAX_ROOM_TEMP_C = "max_room_temp_c"
CONF_INTERNAL_TEMP_SENSOR = "internal_temp_sensor"
# Energy dashboard: the meter that already includes this consumer (up to
# 0.4.0b2; now its circuit, CONF_CIRCUIT, says it).
CONF_ENERGY_PARENT = "energy_parent"
# Consumer form: measure the real power now (not stored).
CONF_MEASURE = "measure"

# A resistive load (water heater, plain radiator) is only switched and
# metered; a storage heater also has an internal probe, so it can be
# tempered. An air conditioner is driven through its own thermostat
# (a climate entity) instead of a relay.
KIND_RESISTIVE_LOAD = "resistive_load"
KIND_STORAGE_HEATER = "storage_heater"
KIND_AIR_CONDITIONER = "air_conditioner"
KINDS = (KIND_RESISTIVE_LOAD, KIND_STORAGE_HEATER, KIND_AIR_CONDITIONER)

# Air conditioners: the mode GausSolar switches them on in (chosen in the
# panel); off is always the thermostat's "off" mode. Its setpoint, fan and
# presets are left as the user set them.
AC_MODES = ("heat", "cool")
# Installation-wide mode, chosen in the panel. Heat (winter): storage
# heaters and air conditioners (in Heat) run. Cool (summer): every air
# conditioner goes to Cool and every storage heater to Off; resistive loads
# (water heater, pool) are left alone. Its values are AC_MODES.
SEASON_HEAT = "heat"
SEASON_COOL = "cool"
SEASONS = (SEASON_HEAT, SEASON_COOL)
DEFAULT_SEASON = SEASON_HEAT
# A single air conditioner has a compressor (outdoor unit) of its own; the
# indoor units of a multisplit share one. Units of a multisplit with the
# same meter (or none) are taken to share the same compressor.
CONF_AC_SYSTEM = "ac_system"
AC_SINGLE = "single"
AC_MULTISPLIT = "multisplit"
AC_SYSTEMS = (AC_SINGLE, AC_MULTISPLIT)
# An air conditioner's nominal power is its maximum; past the start-up it
# usually draws about half of it (what GausSolar reserves for it).
AC_RUNNING_SHARE = 0.5

# Not asked at setup; stored with these defaults and changed in the panel.
DEFAULT_CUTOFF_PCT = 10
DEFAULT_MAX_ROOM_TEMP_C = 23  # Storage heaters only.

MIN_NOMINAL_POWER_W = 500
MAX_NOMINAL_POWER_W = 20_000

# Internal probe step: extra choices next to the device's probes.
PROBE_NONE = "none"
PROBE_REFRESH = "refresh"
# A probe this much hotter than the others is preselected as internal.
PROBE_HOTTER_BY_C = 10
