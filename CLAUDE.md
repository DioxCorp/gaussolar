# CLAUDE.md — GausSolar

Public Home Assistant custom integration (HACS): solar surplus load manager. Domain `gaussolar`.

## Source of truth
- At the start of every session, read `docs/privado/CONTEXTO.md` if it exists. It is local-only and git-ignored: never commit it or copy its installation data into code or public docs.
- `docs/DECISIONES.md` holds every agreed design decision (in Spanish). Read it before coding. If code and that file disagree, ask; do not silently change rules.
- When a decision changes, update `docs/DECISIONES.md` in the same PR.

## Language
- Talk to the user in Spanish. Code, comments, commit messages, PRs and README in English.
- UI strings go in `translations/en.json` and `translations/es.json` (always both).

## Architecture
- `custom_components/gaussolar/engine.py` (and siblings) = pure Python decision engine, NO `homeassistant` imports, fully unit tested.
- HA glue (coordinator, config/options flow, platforms) stays thin and only translates between HA entities and the engine.
- Event-driven (state-change listeners + timers), never fast polling. Single arbiter; commands idempotent, rate limited, state verified after each command. Persist state across restarts.
- Invalid/unavailable sensors are never treated as "cold" or zero; the load stops and the turn passes.

## Workflow
- Work on a branch and open a PR to `main`; never push to `main` directly. No separate reviewer: once tests pass, merge the PR yourself when the user (the owner) has asked for or approved the change. Do not request reviews.
- Small commits. Run `pytest` before every PR.
- Test HA: `docker compose up -d` (HA 2026.12.2, isolated from production). Never touch the production HA.

## Security
- Never commit tokens, passwords, IPs, Node-RED exports or HA secrets. The repo is public.
- Do not set `ANTHROPIC_API_KEY` in this environment (the Pro login is used).
