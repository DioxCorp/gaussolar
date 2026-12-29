<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/DioxCorp/gaussolar/main/assets/logo/gaussolar-icon-dark.svg">
    <img src="https://raw.githubusercontent.com/DioxCorp/gaussolar/main/assets/logo/gaussolar-icon-light.svg" alt="GausSolar logo" width="160">
  </picture>
</p>

<h1 align="center">GausSolar</h1>

<p align="center"><b>Your solar surplus, put to work.</b></p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=DioxCorp&amp;repository=gaussolar&amp;category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open this repository in the Marketplace"></a>
  <a href="https://my.home-assistant.io/redirect/config_flow_start/?domain=gaussolar"><img src="https://my.home-assistant.io/badges/config_flow_start.svg" alt="Open your Home Assistant instance and add the GausSolar integration"></a>
</p>

<p align="center">
  <a href="https://github.com/DioxCorp/gaussolar/releases"><img src="https://img.shields.io/github/v/release/DioxCorp/gaussolar?label=release" alt="Latest release"></a>
  <a href="https://github.com/DioxCorp/gaussolar/releases"><img src="https://img.shields.io/github/v/release/DioxCorp/gaussolar?include_prereleases&amp;label=beta&amp;color=orange" alt="Latest beta"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2026.12%2B-41BDF5.svg" alt="Home Assistant 2026.12+">
  <a href="https://github.com/DioxCorp/gaussolar/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/DioxCorp/gaussolar/tests.yml?branch=main&amp;label=tests" alt="Tests"></a>
  <a href="https://github.com/DioxCorp/gaussolar/actions/workflows/validate.yml"><img src="https://img.shields.io/github/actions/workflow/status/DioxCorp/gaussolar/validate.yml?branch=main&amp;label=Marketplace%20%2F%20hassfest" alt="Marketplace / hassfest validation"></a>
  <a href="https://github.com/DioxCorp/gaussolar/blob/main/LICENSE"><img src="https://img.shields.io/github/license/DioxCorp/gaussolar?label=license" alt="License: MIT"></a>
</p>

Solar surplus load manager for Home Assistant: storage heaters, simple radiators, water heaters and air conditioners, switched on and off by PV production, base consumption, battery state of charge and a priority order.

> **Status: 0.6.0 (stable).** A new installation starts **Stopped**: it touches no relay until you switch it to Automatic.

**Stable and beta versions.** Stable versions (`0.5.0`, `0.5.1`…) are normal GitHub releases: the Marketplace offers them to everyone. Betas of the next version (`0.6.0b1`, `0.6.0b2`…) are published as GitHub *pre-releases*, so you only get them if you turn on beta versions for GausSolar in the Marketplace (its page, ⋮ menu). Betas bring new features first and may still change.

- Design decisions (in Spanish): [docs/DECISIONES.md](docs/DECISIONES.md)
- How the code works, step by step for non-programmers (in Spanish): [docs/guia/](docs/guia/README.md)
- Questions and ideas: [Discussions](https://github.com/DioxCorp/gaussolar/discussions); bugs: [Issues](https://github.com/DioxCorp/gaussolar/issues) (English or Spanish)
- Contributing: [CONTRIBUTING.md](CONTRIBUTING.md)
- Logo and brand files (free to reuse): [assets/logo/](assets/logo/)
- License: MIT

## Screenshots

The GausSolar panel at a sunny midday (example data): priority list, live readings, state of each consumer and the day's history.

<p align="center">
  <img src="https://raw.githubusercontent.com/DioxCorp/gaussolar/main/assets/screenshots/panel.webp" alt="GausSolar panel: priority list, readings and history" width="760">
</p>

<details>
<summary>On a phone, and the Settings tab</summary>

<p align="center">
  <img src="https://raw.githubusercontent.com/DioxCorp/gaussolar/main/assets/screenshots/panel-mobile.webp" alt="GausSolar panel on a phone" width="300">
  <img src="https://raw.githubusercontent.com/DioxCorp/gaussolar/main/assets/screenshots/settings.webp" alt="GausSolar Settings tab" width="520">
</p>
</details>

## How it decides

- **Start:** the first waiting consumer in the priority list starts when production ≥ base load + power already committed + 1.25 × its nominal power, held for 5 minutes (dips under 1 minute are forgiven). When a consumer leaves its slot on its own (finished, or no reading), the next one only needs 1 minute.
- **Stop:** when production does not cover base load + committed power for 1 minute, the last consumer started is switched off (one per minute).
- **Full:** a consumer with its own meter that drops below 1/10 of its nominal power for 1 minute is *Discharged* and frees its slot until 06:00 (a Forced one stays on and only frees its slot while it draws nothing).
- **Templar** (storage heaters with an internal probe): heat only up to a range of the internal probe (by default 30–60, 60–90 or 90–120 °C), for empty rooms.
- **Battery:** below 40 % (or without a reading) only one consumer runs at a time, from 40 % to 75 % two, from 75 % no limit.
- **Invalid readings** are never taken as zero or cold: the consumer stops and the turn passes.
- **Restarts:** after a restart of Home Assistant of up to 15 minutes (an update, for example), the consumers that were on stay on and the start countdown goes on where it was.

## Requirements

- Home Assistant 2026.12 or newer.
- The Marketplace (Settings → Marketplace, built into Home Assistant since 2026.11; formerly [HACS](https://hacs.xyz)).
- One relay (a `switch` entity) per load. A power meter per load is strongly recommended.

## Installation (Marketplace)

[![Open your Home Assistant instance and open this repository in the Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=DioxCorp&repository=gaussolar&category=integration)

1. Click the button above, or in Settings → Marketplace → ⋮ → **Custom repositories** add `https://github.com/DioxCorp/gaussolar` as type **Integration**.
2. Download **GausSolar** from its Marketplace page.
3. Restart Home Assistant.
4. Settings → Devices & services → **Add integration** → GausSolar, or this button:

   [![Open your Home Assistant instance and add the GausSolar integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=gaussolar)

    The form comes prefilled with the sensors the Energy dashboard uses (every inverter, the grid meter, the battery) and a weather entity; keep them to follow the Energy dashboard (picked up again whenever it changes) or choose others. Add the base consumption and, with a grid meter, the contracted power. A price-based control source, if one is installed, is taken on its own (change it with **Reconfigure**).
5. If some consumers hang from a line with its own meter and breaker (a floor, the garage), **Add circuit** for each one: name, the sensor measuring it (A or W) and its breaker rating.
6. **Add consumer** for each load: type, name, room, device, relay, meter, nominal power, for storage heaters the internal and room probes and, if there are circuits, the circuit it hangs from.

## Using it

- **GausSolar panel** (sidebar, admins only): live production, battery and consumers; priority order (drag or arrows, then save); the **Stop automation / Start automation** control; the data log download.
- **Stopped** (default on a new installation, and the red **Stop automation** button): every relay is switched off once, then GausSolar only watches and logs what it would do. You can switch loads by hand.
- **Automatic**: GausSolar switches the loads with the surplus. Loads switched on by hand become Forced.
- **Thermostat per storage heater** in its room (Auto / Heat = Forced / Off) and a **mode selector** for other loads. Forced and Off go back to Auto at 06:00 (except Forced + Templar, which keeps running).
- **Air conditioners** are switched through their own thermostat (a `climate` entity, e.g. an ESPHome Wi-Fi module): on in Heat or Cool as chosen in the panel, off with Off. Setpoint, fan and presets are left as you set them; at its setpoint it stays on (no 1/10 rule). You give its maximum power and GausSolar reserves half of it; with a power meter (any, e.g. a clamp on the outdoor unit) it trusts the measured power once no unit has started or stopped for 5 minutes. The indoor units of a multisplit share the meter (added once to the Energy dashboard). Once every unit of a compressor is off, none starts again for 5 minutes (Settings tab). Changing its mode from outside (remote, its app) makes it Forced in that mode.
- **Heat / Cool mode** for the whole installation, next to the Stop button in the panel (also a "Season" select entity): Heat runs storage heaters and air conditioners in Heat; Cool sends every air conditioner to Cool and every storage heater to Off, leaving resistive loads (water heater, pool) alone.
- A consumer added while it is on stays on, in Forced.
- A Forced load in Charge whose own thermostat cuts (full) stays Forced with its relay on, but frees its slot while it draws nothing; when it draws again it takes the slot back.
- **Bad weather keeps forced loads**: with an optional weather entity, if the day of the cycle reset is forecast cloudy, rainy, snowy or foggy, the cycle reset keeps the consumers you forced, so you do not have to force them every day without sun.
- **Contracted power**: with an optional grid meter (the utility meter, positive when drawing from the grid; or its drawn and sent power as two sensors) and the contracted power in the Settings tab, GausSolar never starts a consumer that would take the grid above the contracted power minus a safety margin (300 W by default), and if the grid goes over it, it switches consumers off one by one every few seconds: automatic first, then forced, air conditioners last. A forced consumer that is cut stays Forced, paused, and comes back on its own once the grid has had room for it for 2 minutes (a short spike, such as a cooking plate keeping its temperature, no longer leaves it off). A forced consumer that would take the grid over that limit is not switched on in the first place: it waits, still Forced, until there is room (shown as "waiting for room on the grid").
- **Circuit current limits**: circuits are added on the integration page (**Add circuit**): a name, the meter measuring the line (current or power) and its breaker rating; each consumer says which circuit it hangs from (one level, like the Energy dashboard). GausSolar never starts a consumer on a circuit that would exceed its rating, and cuts its consumers one by one if the circuit goes over it for 10 s. Each circuit gets a current sensor on the GausSolar device, and is added to the Energy dashboard with its consumers inside when its meter has an energy counter.
- **Price-based control source** (optional): three entities from another integration or your own templates. *Loads on cheap grid* (on: storage heaters in Charge and resistive loads may run on the grid within the contracted power), *Stop loads* (price peak: everything off except air conditioners; forced loads resume afterwards) and *Next cycle reset* (a timestamp used instead of 06:00). Unavailable = off.
- **Measured base load with a high battery**: from a battery level (90 % by default, Settings tab; 0 = never) GausSolar measures what the house really uses (production + grid + battery − its own loads, 5-minute average) and uses it instead of the fixed base load, to start and to stop loads, so a full battery no longer sends the surplus to the grid. It needs the Energy dashboard's battery power and grid sensors; with any reading missing, the fixed base load is used.
- **Settings** tab in the panel: start wait, handover wait, cut delay, dip tolerance, base load, measured base load threshold, start margin, compressor rest, contracted power, battery tiers and the temperatures of the three Templar ranges, each with its default.
- **Purpose** per storage heater with an internal probe, in the panel: Charge (until its own thermostat cuts) or Templar 30–60 / 60–90 / 90–120 °C. In Forced, Templar works as a thermostat on the internal probe, with or without sun.
- **Energy dashboard** (optional, on by default; a checkbox in the setup and in **Reconfigure**): each consumer is added to Energy → Individual devices, using its meter's kWh counter or an estimate. GausSolar never changes other integrations' entities nor the dashboard entries you added: if the meter's counter ships disabled, the estimate is used and a Repairs notice lists the counters you may enable.
- **Data log**: one CSV per day in `<config>/gaussolar_log/` (7 days), downloadable from the panel.

## Removing it

Settings → Devices & services → GausSolar → ⋮ → Delete. The entries it added to the Energy dashboard are removed; relays are left as they are.
