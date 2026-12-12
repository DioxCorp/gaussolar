# Test Home Assistant

A local Home Assistant, isolated from production, to try GausSolar by hand.
Never point it at real devices and never expose port 8123 to the internet.

## Start

```bash
docker compose up -d
```

Then open `http://<host>:8123` and create a **test** user (never reuse a
production password). `dev/config/` holds the instance's data and is
git-ignored, except `.gitkeep`.

## Simulated devices

`dev/packages/gaussolar_sim.yaml` creates simulated devices driven by
helpers you can move by hand. It is mounted into `/config/packages`. Enable
packages once by adding this to `dev/config/configuration.yaml` and
restarting:

```yaml
homeassistant:
  packages: !include_dir_named packages
```

| Entity | What it simulates |
|---|---|
| `sensor.sim_pv1_power` | Inverter 1, in W (slider "Sim · Inversor 1") |
| `sensor.sim_pv2_power` | Inverter 2, in **kW** (tests unit conversion) |
| `sensor.sim_battery_soc` | Battery state of charge, % |
| `sensor.sim_room_temp` | Room temperature, °C |
| `switch.sim_radiator_1`, `_2`, `_3`, `switch.sim_water_heater` | Relays |
| `sensor.sim_radiator_1_power`, `_2`, `_3`, `sensor.sim_water_heater_power` | Power meters: nominal power while ON (1600, 1600, 1000, 2000 W), 8 W if "termostato cortado" is ON, 0 W while OFF |
| `sensor.sim_radiator_1_internal_temp`, `_2` | Internal probes of the accumulators (slider up to 140 °C to test invalid readings) |

The "Sim · Fallo …" toggles make the matching sensor unavailable, to test
how GausSolar handles invalid readings. The "Sim · (interno) relé …" toggles
only back the simulated switches; use the switches instead.

## Check the configuration and logs

```bash
docker exec ha-gaussolar-test python -m homeassistant --script check_config -c /config
docker logs ha-gaussolar-test
```
