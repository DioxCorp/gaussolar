# Contributing to GausSolar

Thanks for helping. GausSolar switches real heaters and water heaters, so
changes are reviewed carefully. This page is the short version; the long,
beginner-friendly guide to how the code works is in Spanish:
[docs/guia/](docs/guia/README.md).

## Before you code

- **Rules first.** Every agreed behaviour (start margin, delays, 1/10 cutoff,
  battery limit, cycle reset…) is written in
  [docs/DECISIONES.md](docs/DECISIONES.md) (Spanish). If you want to change a
  rule, open an issue or change that file in the same pull request, and say
  why.
- **Open an issue** for anything bigger than a small fix, so we can agree on
  the approach before you spend time on it.

## Architecture in three lines

- `custom_components/gaussolar/engine.py` is a pure-Python decision engine:
  **no `homeassistant` imports** (a test enforces it). All rules live there and
  are unit tested.
- `manager.py` is the single arbiter: it reads Home Assistant states, calls the
  engine, sends `switch.turn_on/off`, verifies relays and persists state.
- Everything else (config flow, entities, panel) is thin glue.

Event-driven only (state-change listeners and timers), never fast polling. An
invalid or unavailable reading is `None`, never zero or "cold".

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_dev.txt
.venv/bin/python -m pytest -q
```

A test Home Assistant with simulated PV, battery and appliances:
`docker compose up -d` (see [dev/README.md](dev/README.md)). Never point it at
real devices.

## Pull requests

- Work on a branch; never push to `main`.
- Small commits; English for code, comments, commits and PRs.
- Every user-facing string goes in **both** `translations/en.json` and
  `translations/es.json` (and both language blocks of the panel's `TEXT`).
- Add or update tests for every behaviour change; `pytest` must pass.
- Update `docs/DECISIONES.md` in the same PR when a rule changes.
- **Never commit secrets**: tokens, passwords, IP addresses of a real home,
  Node-RED exports or Home Assistant secrets. The repository is public.

## Releases

There are two release lines (decided 2026-12-19):

- **Stable** (`vX.Y.Z`, e.g. `v0.5.0`, `v0.5.1`): a normal GitHub release.
  The Marketplace offers it to every user.
- **Beta** (`vX.Y.ZbN`, e.g. `v0.6.0b1`): a GitHub **pre-release**. The
  Marketplace only offers it to users who turned on beta versions for
  GausSolar. Betas are the day-to-day development of the next version.

`main` is where the next version is developed; stable versions are tagged
from `main` when a beta has proven itself. An urgent fix for the current
stable version while `main` holds unreleased features goes on a branch
`release/X.Y` made from the stable tag, released as `vX.Y.Z+1`, and merged
back into `main`.

A release is its own PR that only bumps `version` in
`custom_components/gaussolar/manifest.json` and the status line of
`README.md`. After it is merged, the GitHub release is created from `main`
(or from `release/X.Y`), marked as pre-release for a beta.
