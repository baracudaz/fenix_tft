"""Tests for the Fenix TFT coordinator."""

from __future__ import annotations

import dataclasses
import logging
from datetime import timedelta

import pytest
from homeassistant.config_entries import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from pyfenixcontrol import (
    EnergyPeriod,
    FenixControlAuthError,
    FenixControlConnectionError,
    FenixControlResponseError,
)

from custom_components.fenix_tft.const import (
    DOMAIN,
    ENERGY_WINDOW,
    HVAC_ACTION_HEATING,
    HVAC_ACTION_IDLE,
    HVAC_ACTION_OFF,
    PRESET_MODE_DEFROST,
    PRESET_MODE_MANUAL,
    PRESET_MODE_OFF,
    PRESET_MODE_PROGRAM,
)
from custom_components.fenix_tft.coordinator import (
    CONSECUTIVE_FAILURES_BEFORE_ISSUE,
    FenixTFTCoordinator,
)
from custom_components.fenix_tft.helpers import energy_bucket_offset

from .conftest import (
    MOCK_DEVICE,
    MOCK_DEVICE_HOLIDAY,
    MOCK_DEVICE_ID,
    MOCK_DEVICE_ID_2,
    MOCK_INSTALLATION,
    MOCK_INSTALLATION_ID,
    MOCK_ROOM_ID,
    energy_bucket,
    mock_energy,
)


@pytest.fixture
def coordinator(hass, mock_config_entry, mock_client):
    """Return a FenixTFTCoordinator with a mock client."""
    mock_config_entry.add_to_hass(hass)
    return FenixTFTCoordinator(
        hass=hass,
        client=mock_client,
        config_entry=mock_config_entry,
    )


async def test_coordinator_update_success(coordinator, mock_client):
    """Test a successful data fetch populates coordinator.data."""
    coordinator.data = await coordinator._async_update_data()

    assert list(coordinator.data.devices) == [MOCK_DEVICE_ID]
    device = coordinator.data.devices[MOCK_DEVICE_ID]
    assert device.room_temperature == pytest.approx(19.2)
    assert device.target_temperature == pytest.approx(22.5)
    assert device.floor_temperature == pytest.approx(20.0)
    mock_client.get_devices.assert_awaited_once_with([MOCK_INSTALLATION])


async def test_coordinator_sums_daily_energy(coordinator, mock_client):
    """Test today's energy is the sum of the room's processed hourly values."""
    data = await coordinator._async_update_data()

    assert data.daily_energy[MOCK_DEVICE_ID] == pytest.approx(200.5)
    installation_id, room_id, start, end, period = (
        mock_client.get_room_energy.call_args.args
    )
    assert (installation_id, room_id, period) == (
        MOCK_INSTALLATION_ID,
        MOCK_ROOM_ID,
        EnergyPeriod.HOUR,
    )
    assert start <= end


async def test_coordinator_no_energy_data_is_zero(coordinator, mock_client):
    """Test an empty energy response means nothing consumed yet today."""
    mock_client.get_room_energy.side_effect = None
    mock_client.get_room_energy.return_value = []

    data = await coordinator._async_update_data()

    assert data.daily_energy[MOCK_DEVICE_ID] == 0.0


async def test_coordinator_energy_error_does_not_fail_update(coordinator, mock_client):
    """Test a failed energy request yields None but keeps the device state."""
    mock_client.get_room_energy.side_effect = FenixControlResponseError("boom", 500)

    data = await coordinator._async_update_data()

    assert data.daily_energy[MOCK_DEVICE_ID] is None
    assert MOCK_DEVICE_ID in data.devices


async def test_coordinator_triggers_installation_update(coordinator, mock_client):
    """Test each installation with devices is asked to report fresh values."""
    await coordinator._async_update_data()

    mock_client.trigger_installation_update.assert_awaited_once_with(
        MOCK_INSTALLATION_ID
    )


async def test_coordinator_trigger_error_does_not_fail_update(coordinator, mock_client):
    """Test the best-effort trigger request never fails the refresh."""
    mock_client.trigger_installation_update.side_effect = FenixControlResponseError(
        "HTTP 500", 500
    )

    data = await coordinator._async_update_data()

    assert MOCK_DEVICE_ID in data.devices


@pytest.mark.parametrize(
    "method", ["get_installations", "trigger_installation_update", "get_room_energy"]
)
async def test_coordinator_auth_error_raises_config_entry_auth_failed(
    coordinator, mock_client, method, caplog
):
    """Test an auth error anywhere in the refresh starts reauthentication."""
    getattr(mock_client, method).side_effect = FenixControlAuthError("Login failed")

    with pytest.raises(ConfigEntryAuthFailed):
        await coordinator._async_update_data()

    # Logged once as a warning, without a traceback
    records = [r for r in caplog.records if r.name.endswith("fenix_tft.coordinator")]
    assert [r.levelno for r in records if r.levelno > logging.INFO] == [logging.WARNING]
    assert all(r.exc_info is None for r in records)


@pytest.mark.parametrize(
    "error",
    [FenixControlConnectionError("down"), FenixControlResponseError("HTTP 503", 503)],
)
async def test_coordinator_update_api_error_raises_update_failed(
    coordinator, mock_client, error
):
    """Test that connection and response errors raise UpdateFailed."""
    mock_client.get_devices.side_effect = error

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()


async def test_coordinator_creates_repair_issue_after_consecutive_failures(
    hass, coordinator, mock_client
):
    """Test that repeated failures create a repair issue."""
    mock_client.get_installations.side_effect = FenixControlConnectionError(
        "connection error"
    )

    for _ in range(CONSECUTIVE_FAILURES_BEFORE_ISSUE):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    issue = ir.async_get(hass).async_get_issue(
        DOMAIN, coordinator._unavailable_issue_id
    )
    assert issue is not None
    assert issue.severity == ir.IssueSeverity.WARNING


async def test_coordinator_clears_repair_issue_on_success(
    hass, coordinator, mock_client
):
    """Test that a successful fetch after failures clears the repair issue."""
    mock_client.get_installations.side_effect = FenixControlConnectionError(
        "connection error"
    )

    # Trigger enough failures to create the repair issue
    for _ in range(CONSECUTIVE_FAILURES_BEFORE_ISSUE):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, coordinator._unavailable_issue_id)
        is not None
    )

    # Now succeed
    mock_client.get_installations.side_effect = None
    await coordinator._async_update_data()

    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, coordinator._unavailable_issue_id)
        is None
    )


async def test_coordinator_no_repair_issue_below_threshold(
    hass, coordinator, mock_client
):
    """Test no repair issue is created below the failure threshold."""
    mock_client.get_installations.side_effect = FenixControlConnectionError("blip")

    for _ in range(CONSECUTIVE_FAILURES_BEFORE_ISSUE - 1):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    assert (
        ir.async_get(hass).async_get_issue(DOMAIN, coordinator._unavailable_issue_id)
        is None
    )


async def test_optimistic_update_sets_preset_and_hvac_action(coordinator):
    """Test that an optimistic update is immediately reflected in coordinator.data."""
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)

    device = coordinator.data.devices[MOCK_DEVICE_ID]
    assert device.preset_mode == PRESET_MODE_OFF
    assert device.hvac_state == HVAC_ACTION_OFF


async def test_optimistic_update_predicts_heating_when_target_above_current(
    coordinator,
):
    """Test HVAC action is predicted as HEATING when target > current temp."""
    coordinator.data = await coordinator._async_update_data()

    # MOCK_DEVICE has target=22.5, current=19.2 so target > current → HEATING predicted
    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_MANUAL)

    assert coordinator.data.devices[MOCK_DEVICE_ID].hvac_state == HVAC_ACTION_HEATING


async def test_optimistic_update_predicts_idle_when_target_below_current(
    coordinator, mock_client
):
    """Test HVAC action is predicted as IDLE when target <= current temp."""
    mock_client.get_devices.return_value = [
        dataclasses.replace(MOCK_DEVICE, target_temperature=18.0, room_temperature=22.0)
    ]
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_PROGRAM)

    assert coordinator.data.devices[MOCK_DEVICE_ID].hvac_state == HVAC_ACTION_IDLE


async def test_optimistic_update_survives_refresh(coordinator):
    """Test a pending optimistic update is overlaid on freshly fetched data."""
    coordinator.data = await coordinator._async_update_data()
    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)

    coordinator.data = await coordinator._async_update_data()

    assert coordinator.data.devices[MOCK_DEVICE_ID].preset_mode == PRESET_MODE_OFF
    assert coordinator.pending_optimistic_update_count == 1


async def test_slow_poll_keeps_command_made_during_it(
    coordinator, mock_client, monkeypatch
):
    """Test a poll that started before a command doesn't revert it, however slow."""
    coordinator.data = await coordinator._async_update_data()
    clock = [1000.0]
    monkeypatch.setattr(coordinator.hass.loop, "time", lambda: clock[0])

    async def slow_get_devices(*args):
        # The command arrives while the poll waits for the cloud ...
        clock[0] += 1
        coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)
        # ... and the poll returns long after the optimistic window
        clock[0] += 60
        return [MOCK_DEVICE]

    mock_client.get_devices.side_effect = slow_get_devices
    coordinator.data = await coordinator._async_update_data()

    assert coordinator.data.devices[MOCK_DEVICE_ID].preset_mode == PRESET_MODE_OFF
    assert coordinator.pending_optimistic_update_count == 1


async def test_optimistic_mode_change_clears_active_setpoint(coordinator, mock_client):
    """Test the old mode's active setpoint (Sp) isn't shown for the new mode."""
    defrost = dataclasses.replace(
        MOCK_DEVICE, preset_mode=PRESET_MODE_DEFROST, active_target_temperature=7.0
    )
    mock_client.get_devices.return_value = [defrost]
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_PROGRAM)
    assert coordinator.data.devices[MOCK_DEVICE_ID].active_target_temperature is None

    # A poll before the thermostat has switched still reports Defrost's Sp
    coordinator.data = await coordinator._async_update_data()
    device = coordinator.data.devices[MOCK_DEVICE_ID]
    assert device.preset_mode == PRESET_MODE_PROGRAM
    assert device.active_target_temperature is None

    # Once the thermostat reports the program, its setpoint is shown
    mock_client.get_devices.return_value = [
        dataclasses.replace(
            defrost, preset_mode=PRESET_MODE_PROGRAM, active_target_temperature=21.0
        )
    ]
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.data.devices[MOCK_DEVICE_ID].active_target_temperature == 21.0


async def test_optimistic_update_expires_on_next_refresh(coordinator):
    """Test that an optimistic update is overwritten after it expires."""
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)
    assert coordinator.pending_optimistic_update_count == 1

    # Simulate expiry by backdating the timestamp
    device_id, (preset, hvac, _timestamp, target) = next(
        iter(coordinator._optimistic_updates.items())
    )
    coordinator._optimistic_updates[device_id] = (preset, hvac, 0.0, target)

    # Second refresh should clear the expired optimistic update
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.pending_optimistic_update_count == 0

    # Data should revert to API values
    assert (
        coordinator.data.devices[MOCK_DEVICE_ID].preset_mode == MOCK_DEVICE.preset_mode
    )


async def test_optimistic_update_unknown_device_is_ignored(coordinator):
    """Test an optimistic update for an unknown device changes nothing."""
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode("UNKNOWN", PRESET_MODE_OFF)

    assert coordinator.pending_optimistic_update_count == 0


async def test_holiday_found_by_poll_wins_over_optimistic_update(
    coordinator, mock_client
):
    """Test a poll that finds a new holiday isn't overlaid with a command."""
    coordinator.data = await coordinator._async_update_data()
    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)

    mock_client.get_devices.return_value = [MOCK_DEVICE_HOLIDAY]
    coordinator.data = await coordinator._async_update_data()

    assert coordinator.data.devices[MOCK_DEVICE_ID] == MOCK_DEVICE_HOLIDAY
    assert coordinator.pending_optimistic_update_count == 0


async def test_optimistic_update_ignored_during_holiday(coordinator, mock_client):
    """Test a command finishing after a poll found a holiday changes nothing."""
    mock_client.get_devices.return_value = [MOCK_DEVICE_HOLIDAY]
    coordinator.data = await coordinator._async_update_data()

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_OFF)

    assert coordinator.data.devices[MOCK_DEVICE_ID] == MOCK_DEVICE_HOLIDAY
    assert coordinator.pending_optimistic_update_count == 0


async def test_coordinator_pending_optimistic_count(coordinator):
    """Test the pending_optimistic_update_count property."""
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.pending_optimistic_update_count == 0

    coordinator.update_device_preset_mode(MOCK_DEVICE_ID, PRESET_MODE_MANUAL)
    assert coordinator.pending_optimistic_update_count == 1


async def test_coordinator_fetches_each_room_once(
    coordinator, mock_client, mock_import_recent_energy
):
    """Test thermostats sharing a room share one request and one statistic."""
    second = dataclasses.replace(MOCK_DEVICE, id=MOCK_DEVICE_ID_2)
    mock_client.get_devices.return_value = [MOCK_DEVICE, second]

    data = await coordinator._async_update_data()

    mock_client.get_room_energy.assert_awaited_once()
    _, _, start, end, _ = mock_client.get_room_energy.call_args.args
    assert end - start >= ENERGY_WINDOW
    # The cloud leaves out the bucket stamped at the end: end after this hour
    assert end > dt_util.utcnow()
    assert list(data.room_energy) == [MOCK_ROOM_ID]
    assert data.room_energy[MOCK_ROOM_ID].name == "Home Living Room"
    assert data.daily_energy[MOCK_DEVICE_ID_2] == pytest.approx(200.5)
    mock_import_recent_energy.assert_awaited_once()


async def test_coordinator_daily_energy_only_counts_today(coordinator, mock_client):
    """Test a TFT bucket counts for the day of the hour it covers (stamp - 1 h)."""
    midnight = dt_util.start_of_local_day()
    mock_client.get_room_energy.side_effect = None
    mock_client.get_room_energy.return_value = [
        energy_bucket(midnight - timedelta(hours=1), 550.0),
        energy_bucket(midnight, 1000.0),
        energy_bucket(midnight + timedelta(hours=1), 300.0),
    ]

    data = await coordinator._async_update_data()

    # The bucket stamped at midnight covers yesterday's last hour
    assert data.daily_energy[MOCK_DEVICE_ID] == pytest.approx(300.0)
    assert len(data.room_energy[MOCK_ROOM_ID].buckets) == 3


async def test_coordinator_no_energy_without_room(coordinator, mock_client):
    """Test a thermostat without a room gets no energy and no request."""
    mock_client.get_devices.return_value = [
        dataclasses.replace(MOCK_DEVICE, room_id=None)
    ]

    data = await coordinator._async_update_data()

    mock_client.get_room_energy.assert_not_awaited()
    assert data.daily_energy[MOCK_DEVICE_ID] is None
    assert data.room_energy == {}


async def test_coordinator_imports_energy_only_when_changed(
    coordinator, mock_client, mock_import_recent_energy
):
    """Test energy statistics are written again only after the buckets change."""
    await coordinator._async_update_data()
    await coordinator._async_update_data()

    mock_import_recent_energy.assert_awaited_once()
    _, room_id, name, buckets, offset = mock_import_recent_energy.call_args.args
    assert (room_id, name) == (MOCK_ROOM_ID, "Home Living Room")
    assert offset == timedelta(hours=1)  # TFT: stamped at the end of the hour
    assert [bucket.processed_value for bucket in buckets] == [120.0, 80.5]

    late = [*mock_energy(), energy_bucket(dt_util.utcnow(), 50.0)]
    mock_client.get_room_energy.side_effect = None
    mock_client.get_room_energy.return_value = late
    await coordinator._async_update_data()

    assert mock_import_recent_energy.await_count == 2
    buckets = mock_import_recent_energy.call_args.args[3]
    assert [bucket.processed_value for bucket in buckets] == [120.0, 80.5, 50.0]


async def test_coordinator_reimports_energy_when_room_is_renamed(
    coordinator, mock_client, mock_import_recent_energy
):
    """Test a renamed room rewrites the statistic although the buckets are the same."""
    await coordinator._async_update_data()
    renamed = dataclasses.replace(
        MOCK_INSTALLATION,
        rooms=(dataclasses.replace(MOCK_INSTALLATION.rooms[0], name="Lounge"),),
    )
    mock_client.get_installations.return_value = [renamed]
    await coordinator._async_update_data()

    assert mock_import_recent_energy.await_count == 2
    assert mock_import_recent_energy.call_args.args[2] == "Home Lounge"


async def test_coordinator_skips_energy_import_without_buckets(
    coordinator, mock_client, mock_import_recent_energy
):
    """Test nothing is imported when the fetch failed or returned nothing."""
    mock_client.get_room_energy.side_effect = FenixControlResponseError("boom", 500)
    await coordinator._async_update_data()
    mock_client.get_room_energy.side_effect = None
    mock_client.get_room_energy.return_value = []
    await coordinator._async_update_data()

    mock_import_recent_energy.assert_not_awaited()


async def test_coordinator_energy_import_error_does_not_fail_update(
    coordinator, mock_import_recent_energy, caplog
):
    """Test a failing statistics import is logged, retried, and keeps polling."""
    mock_import_recent_energy.side_effect = RuntimeError("recorder down")

    data = await coordinator._async_update_data()
    await coordinator._async_update_data()

    assert MOCK_DEVICE_ID in data.devices
    assert "Failed to import energy statistics" in caplog.text
    assert mock_import_recent_energy.await_count == 2


async def test_coordinator_room_name_falls_back_to_device(coordinator, mock_client):
    """Test a room missing from the installation is named after its thermostat."""
    mock_client.get_installations.return_value = [
        dataclasses.replace(MOCK_INSTALLATION, rooms=())
    ]

    data = await coordinator._async_update_data()

    assert data.room_energy[MOCK_ROOM_ID].name == "Home Living Room"


@pytest.mark.parametrize(
    ("device_types", "expected"),
    [
        (["P07542"], timedelta(hours=1)),
        (["P08639"], timedelta(hours=1)),
        (["P08681"], timedelta(0)),
        (["P08681", "P08681"], timedelta(0)),
        (["P08681", "P07542"], timedelta(hours=1)),  # mixed room: TFT shift
        ([None], timedelta(hours=1)),
        ([], timedelta(hours=1)),
    ],
)
def test_energy_bucket_offset(device_types, expected):
    """Only rooms with nothing but WiFi Boxes keep the bucket stamp."""
    assert energy_bucket_offset(device_types) == expected


async def test_coordinator_wifi_box_room_has_no_bucket_offset(
    coordinator, mock_client, mock_import_recent_energy
):
    """A WiFi Box room is imported without the end-of-hour shift."""
    mock_client.get_devices.return_value = [
        dataclasses.replace(MOCK_DEVICE, model="P08681")
    ]
    data = await coordinator._async_update_data()

    assert data.room_energy[MOCK_ROOM_ID].bucket_offset == timedelta(0)
    assert mock_import_recent_energy.call_args.args[4] == timedelta(0)


async def test_coordinator_wifi_box_daily_energy_counts_midnight_bucket(
    coordinator, mock_client
):
    """A WiFi Box bucket stamped at midnight covers today's first hour."""
    midnight = dt_util.start_of_local_day()
    mock_client.get_devices.return_value = [
        dataclasses.replace(MOCK_DEVICE, model="P08681")
    ]
    mock_client.get_room_energy.side_effect = None
    mock_client.get_room_energy.return_value = [
        energy_bucket(midnight - timedelta(hours=1), 550.0),
        energy_bucket(midnight, 1000.0),
        energy_bucket(midnight + timedelta(hours=1), 300.0),
    ]

    data = await coordinator._async_update_data()

    assert data.daily_energy[MOCK_DEVICE_ID] == pytest.approx(1300.0)
