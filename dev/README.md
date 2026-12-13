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

## Simulated inputs

`dev/packages/gaussolar_sim.yaml` creates simulated production, battery and
room temperature, driven by helpers you can move by hand. It is mounted into
`/config/packages`. Enable packages once by adding this to
`dev/config/configuration.yaml` and restarting:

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

The "Sim · Fallo …" toggles make the matching sensor unavailable, to test
how GausSolar handles invalid readings.

## Simulated appliances

`dev/custom_components/gaussolar_sim` is a small test-only integration,
mounted into `/config/custom_components/gaussolar_sim`. Add it once from
*Settings → Devices & services → Add integration → GausSolar Sim*. It
creates one **device** per appliance, like a Shelly relay with add-on
probes, so the GausSolar consumer form can start from the device:

| Device | Entities |
|---|---|
| Sim Termo | Relay, power (2000 W) |
| Sim Radiador 1 | Relay, power (1600 W), two probes named "Temperatura": the **first** is inside the heater |
| Sim Radiador 2 | Same, but the **second** probe is the internal one (wiring order differs, as on real devices) |
| Sim Radiador 3 | Relay, power (1000 W), no probes |

Every device also has a diagnostic chip temperature (disabled, as on a
Shelly) and test switches: "Termostato cortado" (draws 8 W while ON),
"Fallo medidor" and, on radiators 1 and 2, "Fallo sondas" (make the
sensors unavailable).

Physics, every 10 s: while a radiator draws full power its internal probe
rises 1.5 °C; otherwise it cools towards the room temperature
(`input_number.sim_room_temp`). At 90 °C its own thermostat cuts (8 W) and
resumes below 80 °C. The other probe reads the room temperature, 1 °C
higher while the radiator is on. Nothing is kept across restarts.

## Check the configuration and logs

```bash
docker exec ha-gaussolar-test python -m homeassistant --script check_config -c /config
docker logs ha-gaussolar-test
```
