"""Helper functions for Fenix TFT integration (holiday parsing & state)."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.util import dt as dt_util
from pyfenixcontrol import parse_holiday_date

from .const import ENERGY_BUCKET_OFFSET, WIFI_BOX_DEVICE_TYPE

if TYPE_CHECKING:
    from collections.abc import Iterable
    from datetime import datetime

    from pyfenixcontrol import Device


def parse_holiday_end(end_str: str | None) -> datetime | None:
    """
    Parse holiday end date string into timezone-aware datetime.

    Returns None if date is missing, epoch placeholder, or cannot be parsed.
    Note: We only parse the end date (H2) as the start date (H1) is unreliable
    and gets updated dynamically by the Fenix API.
    """
    if (end := parse_holiday_date(end_str)) is None:
        return None
    return end.replace(tzinfo=dt_util.get_default_time_zone())


def energy_bucket_offset(device_types: Iterable[str | None]) -> timedelta:
    """
    Return how far a room's hourly energy stamps lie after the hour they cover.

    TFT thermostats stamp a bucket with the end of its hour, the WiFi Box with
    the start. A room is only treated as a WiFi Box room if all of its devices
    are WiFi Boxes; anything else keeps the TFT shift.
    """
    types = set(device_types)
    if types == {WIFI_BOX_DEVICE_TYPE}:
        return timedelta(0)
    return ENERGY_BUCKET_OFFSET


def device_display_name(dev: Device | None) -> str:
    """Build device name from installation and room names."""
    if not dev:
        return "Fenix TFT"

    installation = dev.installation_name or "Fenix TFT"
    room = dev.name or "Unnamed Device"

    if installation and room:
        return f"{installation} {room}"
    return installation or room or "Fenix TFT"
