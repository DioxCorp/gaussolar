"""The panel's state history, read from Home Assistant's recorder."""

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from .test_manager import W, advance, midday, relays, setup  # noqa: F401


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder must start before Home Assistant."""
    return


async def test_history_of_states_in_priority_order(
    hass, hass_ws_client, hass_admin_user, freezer, relays
):
    from pytest_homeassistant_custom_component.components.recorder.common import (
        async_wait_recording_done,
    )

    midday(freezer)  # Far from midnight: the whole test stays in one day.
    await setup(hass)
    hass.states.async_set("sensor.pv", "3000", W)
    await advance(hass, freezer, 10.5)
    await async_wait_recording_done(hass)
    # A token issued at the moved clock, so it has not expired.
    refresh = await hass.auth.async_create_refresh_token(
        hass_admin_user, "https://example.com/app"
    )
    client = await hass_ws_client(hass, hass.auth.async_create_access_token(refresh))
    await client.send_json_auto_id({"type": "gaussolar/history"})
    result = await client.receive_json()
    assert result["success"], result
    data = result["result"]
    assert [c["name"] for c in data["consumers"]] == ["Radiador 1", "Radiador 2"]
    first = [span["state"] for span in data["consumers"][0]["spans"]]
    assert first[-2:] == ["waiting", "charging"]
    assert data["consumers"][1]["spans"][-1]["state"] == "waiting"
    assert data["consumers"][0]["spans"][-1]["end"] == data["until"]
    assert data["end"] - data["start"] == 24 * 3600 * 1000  # All of today.
    assert data["start"] < data["until"] < data["end"]
    assert len(data["days"]) == 11  # Today and the 10 days the recorder keeps.
    assert data["day"] is None

    await client.send_json_auto_id({"type": "gaussolar/history", "day": "last24"})
    last24 = (await client.receive_json())["result"]
    assert last24["until"] == last24["end"]
    assert last24["end"] - last24["start"] == 24 * 3600 * 1000

    await client.send_json_auto_id({"type": "gaussolar/history", "day": "not a day"})
    assert (await client.receive_json())["error"]["code"] == "invalid_day"
