"""Circuits taken from the Energy dashboard's device hierarchy.

In Settings → Dashboards → Energy, an individual device can be "included
in" another one: a meter on a floor's line holds the devices on that
floor. Every device that holds others is a circuit; the consumers under it
(directly or through other devices) are fed by it. Pure Python: the glue
passes the dashboard's ``device_consumption`` list.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Circuit:
    stat: str  # its kWh counter in the Energy dashboard (the circuit's id)
    name: str
    power_sensor: str | None  # its "stat_rate", if any
    children: tuple[str, ...]  # names of the devices directly under it
    load_ids: frozenset[str]  # consumers anywhere under it


def find_circuits(
    devices: Iterable[Mapping[str, object]],
    consumer_entries: Mapping[str, Iterable[str]] | None = None,
) -> dict[str, Circuit]:
    """Circuits by their kWh counter.

    ``consumer_entries``: per consumer id, the entities that identify it in
    the dashboard (its kWh counter, its power sensor). A device whose
    counter or power sensor is one of them is that consumer.
    """
    devices = [d for d in devices if isinstance(d.get("stat_consumption"), str)]
    by_stat = {str(d["stat_consumption"]): d for d in devices}
    owner: dict[str, str] = {}
    for consumer_id, entities in (consumer_entries or {}).items():
        for entity_id in entities:
            owner.setdefault(entity_id, consumer_id)

    def name(device: Mapping[str, object]) -> str:
        return str(device.get("name") or device["stat_consumption"])

    children: dict[str, list[str]] = {}
    members: dict[str, set[str]] = {}
    for device in devices:
        parent = device.get("included_in_stat")
        if isinstance(parent, str) and parent in by_stat and parent != device["stat_consumption"]:
            children.setdefault(parent, []).append(name(device))
        consumer = owner.get(str(device["stat_consumption"])) or owner.get(
            str(device.get("stat_rate") or "")
        )
        if consumer is None:
            continue
        seen = {str(device["stat_consumption"])}
        while isinstance(parent, str) and parent in by_stat and parent not in seen:
            members.setdefault(parent, set()).add(consumer)
            seen.add(parent)
            parent = by_stat[parent].get("included_in_stat")

    return {
        stat: Circuit(
            stat=stat,
            name=name(by_stat[stat]),
            power_sensor=(str(by_stat[stat]["stat_rate"]) if by_stat[stat].get("stat_rate") else None),
            children=tuple(kids),
            load_ids=frozenset(members.get(stat, ())),
        )
        for stat, kids in children.items()
    }
