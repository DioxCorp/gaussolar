"""The panel's state history, read from Home Assistant's recorder."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, relays, setup  # noqa: F401


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder must start before Home Assistant."""
    return


async def test_history_of_states_in_priority_order(
    hass, hass_ws_client, freezer, relays
):
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
    )

    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    await async_wait_recording_done(hass)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "gaussolar/history"})
    result = await client.receive_json()
    assert result["success"], result
    data = result["result"]
    assert [c["name"] for c in data["consumers"]] == ["Radiador 1", "Radiador 2"]
    first = [span["state"] for span in data["consumers"][0]["spans"]]
    assert first[-2:] == ["waiting", "charging"]
    assert data["consumers"][1]["spans"][-1]["state"] == "waiting"
    assert data["consumers"][0]["spans"][-1]["end"] == data["end"]
    assert len(data["days"]) == 11  # Today and the 10 days the recorder keeps.
    assert data["day"] is None

    await client.send_json_auto_id({"type": "gaussolar/history", "day": "not a day"})
    assert (await client.receive_json())["error"]["code"] == "invalid_day"
