"""Fenix TFT Home Assistant integration package."""

from __future__ import annotations

import asyncio
import dataclasses
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypedDict

import voluptuous as vol
from homeassistant.components.persistent_notification import async_create
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_PASSWORD,
    CONF_USERNAME,
    UnitOfEnergy,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util import dt as dt_util
from pyfenixcontrol import (
    EnergyPeriod,
    FenixControlAuthError,
    FenixControlClient,
    FenixControlError,
    HolidayMode,
    PasswordAuth,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall
    from pyfenixcontrol import Device, EnergyMetric

from .const import (
    API_RATE_LIMIT_DELAY,
    ATTR_DAYS_BACK,
    ATTR_END_DATE,
    ATTR_ENERGY_ENTITY,
    ATTR_IMPORT_ALL_HISTORY,
    ATTR_MODE,
    ATTR_START_DATE,
    DOMAIN,
    ENERGY_BUCKET_OFFSET,
    HOLIDAY_PROPAGATION_DELAY,
    PLATFORMS,
    SERVICE_CANCEL_HOLIDAY_SCHEDULE,
    SERVICE_IMPORT_HISTORICAL_STATISTICS,
    SERVICE_SET_HOLIDAY_SCHEDULE,
    VALID_HOLIDAY_MODES,
)
from .coordinator import FenixTFTCoordinator
from .helpers import energy_bucket_offset
from .statistics import (
    convert_energy_api_data_to_statistics,
    create_energy_statistic_metadata,
    get_first_statistic_time,
)


class FenixTFTRuntimeData(TypedDict):
    """Runtime data stored in the config entry for the Fenix TFT integration."""

    client: FenixControlClient
    coordinator: FenixTFTCoordinator


type FenixTFTConfigEntry = ConfigEntry[FenixTFTRuntimeData]

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# Aggregation thresholds for dynamic period selection
HOURLY_AGGREGATION_MAX_DAYS = 7  # Use hourly for last 7 days
DAILY_AGGREGATION_MAX_DAYS = 90  # Use daily up to 90 days back
DAILY_AGGREGATION_CHUNK_DAYS = 30  # Max days are included in each daily API call
MONTHLY_AGGREGATION_MAX_DAYS = 365  # Use monthly beyond 90 days back
YEARLY_AGGREGATION_CHUNK_DAYS = 365  # Use yearly requests for very old data
FULL_HISTORY_BATCH_DAYS = 365  # Import "all history" in yearly chunks
FULL_HISTORY_EARLIEST_DATE = dt_util.dt.datetime(
    2000, 1, 1, tzinfo=dt_util.UTC
)  # Practical lower bound for progressive backfills


@dataclass(slots=True)
class HistoricalImportSummary:
    """Track imported statistics, raw points, batches, and overall date range."""

    imported_stat_count: int = 0
    imported_raw_points: int = 0
    imported_batches: int = 0
    imported_range_start: dt_util.dt.datetime | None = None
    imported_range_end: dt_util.dt.datetime | None = None

    def track_range(
        self,
        batch_start_time: dt_util.dt.datetime | None,
        batch_end_time: dt_util.dt.datetime | None,
    ) -> None:
        """Expand the tracked overall import range to include a batch."""
        if batch_start_time and (
            self.imported_range_start is None
            or batch_start_time < self.imported_range_start
        ):
            self.imported_range_start = batch_start_time
        if batch_end_time and (
            self.imported_range_end is None or batch_end_time > self.imported_range_end
        ):
            self.imported_range_end = batch_end_time


@dataclass(slots=True)
class HistoricalImportPlan:
    """Describe the date range a historical import should use."""

    end_date: dt_util.dt.datetime
    start_date: dt_util.dt.datetime | None = None
    days_to_import: int | None = None
    import_all_history: bool = False

    def fixed_range(self) -> tuple[dt_util.dt.datetime, dt_util.dt.datetime, int]:
        """Return the validated fixed-range import window."""
        if self.start_date is None or self.days_to_import is None:
            raise ValueError
        return self.start_date, self.end_date, self.days_to_import


# Service schemas
SET_HOLIDAY_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        vol.Required(ATTR_START_DATE): cv.datetime,
        vol.Required(ATTR_END_DATE): cv.datetime,
        vol.Required(ATTR_MODE): vol.In(VALID_HOLIDAY_MODES.keys()),
    }
)

CANCEL_HOLIDAY_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENTITY_ID): cv.entity_id,
    }
)

SERVICE_IMPORT_HISTORICAL_STATISTICS_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_ENERGY_ENTITY): cv.entity_id,
        vol.Optional(ATTR_DAYS_BACK, default=30): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=365)
        ),
        vol.Optional(ATTR_IMPORT_ALL_HISTORY, default=False): cv.boolean,
    }
)


def _get_installation_from_entity(
    hass: HomeAssistant, entity_id: str
) -> tuple[ConfigEntry | None, str | None, str | None]:
    """
    Resolve installation context for an entity via registries.

    Early returns handle missing data; uses named expressions for brevity.
    """
    entity_reg = er.async_get(hass)
    if not (entity_entry := entity_reg.async_get(entity_id)):
        return None, None, None

    entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if entry is None or entry.state is not ConfigEntryState.LOADED:
        return None, None, None

    device_reg = dr.async_get(hass)
    device_entry = (
        device_reg.async_get(entity_entry.device_id) if entity_entry.device_id else None
    )
    if device_entry is None:
        return None, None, None

    device_id = next(
        (
            identifier[1]
            for identifier in device_entry.identifiers
            if identifier[0] == DOMAIN
        ),
        None,
    )
    if device_id is None:
        return None, None, None

    coordinator = entry.runtime_data["coordinator"]
    matched = coordinator.data.devices.get(device_id)
    if matched is None or not matched.installation_id:
        return None, None, None
    return entry, matched.installation_id, matched.installation_name


def _get_device_context_from_entity(
    hass: HomeAssistant, entity_id: str
) -> tuple[ConfigEntry, str, str, str, Device]:
    """
    Extract device context from entity for historical data import.

    Returns:
        Tuple of (config_entry, device_id, room_id, installation_id, device_data)

    Raises:
        ServiceValidationError: If any required context is missing

    """
    entity_reg = er.async_get(hass)
    entity_entry = entity_reg.async_get(entity_id)
    if not entity_entry:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="entity_not_found",
            translation_placeholders={"entity_id": entity_id},
        )

    config_entry = hass.config_entries.async_get_entry(entity_entry.config_entry_id)
    if config_entry is None or config_entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="integration_not_loaded",
        )

    device_reg = dr.async_get(hass)
    device_entry = (
        device_reg.async_get(entity_entry.device_id) if entity_entry.device_id else None
    )
    if device_entry is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="device_not_found",
        )

    device_id = next(
        (
            identifier[1]
            for identifier in device_entry.identifiers
            if identifier[0] == DOMAIN
        ),
        None,
    )
    if device_id is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="device_id_missing",
        )

    # Get device data from coordinator
    coordinator = config_entry.runtime_data["coordinator"]
    device_data = coordinator.data.devices.get(device_id)
    if device_data is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="device_data_not_found",
        )

    room_id = device_data.room_id
    installation_id = device_data.installation_id

    if not room_id or not installation_id:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="room_installation_missing",
        )

    return config_entry, device_id, room_id, installation_id, device_data


def _calculate_import_date_range(
    days_back: int, first_stat_time: dt_util.dt.datetime | None
) -> tuple[dt_util.dt.datetime, dt_util.dt.datetime, int]:
    """
    Calculate the date range for historical data import.

    Since energy data points are day aggregates, we align imports to midnight
    boundaries to avoid overlaps and double-counting. All calculations are done
    in UTC to ensure consistency with the API and recorder.

    Args:
        days_back: Number of days to import (requested count)
        first_stat_time: Timestamp of first existing statistic (if any, in UTC)

    Returns:
        Tuple of (start_date_utc, end_date_utc, actual_days_imported)
        where dates are in UTC and actual_days reflects the real span

    """
    if first_stat_time:
        # Backfilling: import data ending at midnight (start of day) when
        # existing data begins. Since first_stat_time is in UTC from recorder,
        # convert to local to find the day boundary, then back to UTC.
        existing_day_start_local = dt_util.as_local(first_stat_time).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end_date = dt_util.as_utc(existing_day_start_local)
    else:
        # No existing data: import up to midnight (start of today) in UTC
        # to avoid including today's data which the sensor is actively collecting
        today_midnight_local = dt_util.start_of_local_day()
        end_date = dt_util.as_utc(today_midnight_local)

    # Calculate start_date: go back days_back full days from end_date
    # This ensures we import exactly days_back days, not days_back + 1
    start_date = end_date - dt_util.dt.timedelta(days=days_back)

    # Calculate actual days imported (should match days_back for consistency)
    actual_days = (end_date - start_date).days

    return start_date, end_date, actual_days


def _calculate_import_end_date(
    first_stat_time: dt_util.dt.datetime | None,
) -> dt_util.dt.datetime:
    """Return the exclusive end boundary for historical imports."""
    if first_stat_time:
        existing_day_start_local = dt_util.as_local(first_stat_time).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return dt_util.as_utc(existing_day_start_local)

    return dt_util.as_utc(dt_util.start_of_local_day())


def _prepare_historical_import_plan(
    device_name: str,
    days_back: int,
    first_stat_time: dt_util.dt.datetime | None,
    *,
    import_all_history: bool,
) -> HistoricalImportPlan:
    """Build and log the date plan for a historical import request."""
    if import_all_history:
        end_date = _calculate_import_end_date(first_stat_time)
        _LOGGER.info(
            "Import strategy for '%s': progressive backfill before %s until %s",
            device_name,
            end_date.strftime("%Y-%m-%d %H:%M:%S"),
            FULL_HISTORY_EARLIEST_DATE.strftime("%Y-%m-%d %H:%M:%S"),
        )
        return HistoricalImportPlan(end_date=end_date, import_all_history=True)

    start_date, end_date, days_to_import = _calculate_import_date_range(
        days_back, first_stat_time
    )
    if first_stat_time:
        _LOGGER.info(
            "Import strategy for '%s': backfilling %d days before existing data "
            "(first statistic: %s, import range: %s to %s)",
            device_name,
            days_back,
            first_stat_time.strftime("%Y-%m-%d %H:%M:%S"),
            start_date.strftime("%Y-%m-%d %H:%M:%S"),
            end_date.strftime("%Y-%m-%d %H:%M:%S"),
        )
    else:
        _LOGGER.info(
            "Import strategy for '%s': no existing statistics found, "
            "importing %d days from present (import range: %s to %s)",
            device_name,
            days_back,
            start_date.strftime("%Y-%m-%d %H:%M:%S"),
            end_date.strftime("%Y-%m-%d %H:%M:%S"),
        )

    return HistoricalImportPlan(
        end_date=end_date,
        start_date=start_date,
        days_to_import=days_to_import,
    )


def _build_historical_import_start_message(
    device_name: str,
    plan: HistoricalImportPlan,
    first_stat_time: dt_util.dt.datetime | None,
) -> str:
    """Create the start notification message for a historical import."""
    if plan.import_all_history:
        return (
            f"Starting full historical data import for {device_name}. "
            "Older energy history will be imported in yearly batches until no more "
            "data is available. This may take a while."
        )

    import_msg = (
        f"Starting historical data import for {device_name}. Importing "
        f"{plan.days_to_import} days of energy data"
    )
    if first_stat_time:
        import_msg += (
            f" (before existing data from {first_stat_time.strftime('%Y-%m-%d')})"
        )
    return f"{import_msg}. This may take a while."


def _build_historical_import_success_message(
    device_name: str,
    statistic_id: str,
    summary: HistoricalImportSummary,
) -> str:
    """Create the completion notification message for a historical import."""
    if not summary.imported_stat_count:
        return (
            f"No additional historical energy data was available for {device_name}. "
            f"The external statistic ({statistic_id}) is up to date."
        )

    range_msg = ""
    if summary.imported_range_start and summary.imported_range_end:
        range_msg = (
            f" Imported {summary.imported_stat_count} statistic point(s) covering "
            f"{summary.imported_range_start.date()} to "
            f"{summary.imported_range_end.date()} from "
            f"{summary.imported_batches} batch(es)."
        )
    return (
        f"Successfully imported historical energy data for {device_name}."
        f"{range_msg} Data is available as an external statistic ({statistic_id}) "
        "and can be added to the Energy Dashboard."
    )


async def _import_energy_statistics_batch(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    energy_entity_id: str,
    energy_metadata: Any,
    statistic_id: str,
    energy_data: list[EnergyMetric],
    rebase_future_from: dt_util.dt.datetime | None,
) -> tuple[int, float, dt_util.dt.datetime | None, dt_util.dt.datetime | None]:
    """Convert and queue one imported batch of external statistics."""
    energy_stats = convert_energy_api_data_to_statistics(energy_data)
    if not energy_stats:
        return 0, 0.0, None, None

    async_add_external_statistics(hass, energy_metadata, energy_stats)
    imported_sum = float(energy_stats[-1]["sum"] or 0.0)

    if rebase_future_from and imported_sum > 0:
        get_instance(hass).async_adjust_statistics(
            statistic_id,
            rebase_future_from,
            imported_sum,
            UnitOfEnergy.WATT_HOUR,
        )

    _LOGGER.debug(
        "Queued %d imported statistic(s) for '%s' (sum %.2f Wh, rebase_from=%s)",
        len(energy_stats),
        energy_entity_id,
        imported_sum,
        rebase_future_from.isoformat() if rebase_future_from else None,
    )

    return (
        len(energy_stats),
        imported_sum,
        energy_stats[0]["start"],
        energy_stats[-1]["start"],
    )


async def _import_full_history_statistics(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    client: FenixControlClient,
    energy_entity_id: str,
    energy_metadata: Any,
    statistic_id: str,
    installation_id: str,
    room_id: str,
    device_name: str,
    end_date: dt_util.dt.datetime,
    first_stat_time: dt_util.dt.datetime | None,
    *,
    bucket_offset: dt_util.dt.timedelta = ENERGY_BUCKET_OFFSET,
) -> HistoricalImportSummary:
    """Import all available older history in yearly batches."""
    summary = HistoricalImportSummary()
    current_end = end_date
    has_future_stats = first_stat_time is not None

    while current_end > FULL_HISTORY_EARLIEST_DATE:
        batch_start = max(
            FULL_HISTORY_EARLIEST_DATE,
            current_end - dt_util.dt.timedelta(days=FULL_HISTORY_BATCH_DAYS),
        )
        batch_days = (current_end - batch_start).days

        all_energy_data = await _fetch_historical_energy_data(
            client,
            installation_id,
            room_id,
            batch_start,
            current_end,
            batch_days,
            device_name,
            aggregation_reference_end_date=end_date,
            bucket_offset=bucket_offset,
        )

        if all_energy_data:
            summary.imported_batches += 1
            summary.imported_raw_points += len(all_energy_data)
            (
                batch_stat_count,
                _batch_sum,
                batch_range_start,
                batch_range_end,
            ) = await _import_energy_statistics_batch(
                hass,
                energy_entity_id,
                energy_metadata,
                statistic_id,
                all_energy_data,
                current_end if has_future_stats else None,
            )
            summary.imported_stat_count += batch_stat_count
            summary.track_range(batch_range_start, batch_range_end)
            has_future_stats = True

        current_end = batch_start

    return summary


async def _import_fixed_range_statistics(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    client: FenixControlClient,
    energy_entity_id: str,
    energy_metadata: Any,
    statistic_id: str,
    installation_id: str,
    room_id: str,
    device_name: str,
    start_date: dt_util.dt.datetime,
    end_date: dt_util.dt.datetime,
    days_to_import: int,
    first_stat_time: dt_util.dt.datetime | None,
    *,
    bucket_offset: dt_util.dt.timedelta = ENERGY_BUCKET_OFFSET,
) -> HistoricalImportSummary:
    """Import one bounded historical range before the current horizon."""
    summary = HistoricalImportSummary()

    all_energy_data = await _fetch_historical_energy_data(
        client,
        installation_id,
        room_id,
        start_date,
        end_date,
        days_to_import,
        device_name,
        bucket_offset=bucket_offset,
    )

    if not all_energy_data:
        _LOGGER.warning(
            "No data fetched for '%s' in the requested date range (%s to %s). "
            "The device may not have been active during this period.",
            device_name,
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d"),
        )
        return summary

    summary.imported_batches = 1
    summary.imported_raw_points = len(all_energy_data)
    (
        summary.imported_stat_count,
        _batch_sum,
        batch_range_start,
        batch_range_end,
    ) = await _import_energy_statistics_batch(
        hass,
        energy_entity_id,
        energy_metadata,
        statistic_id,
        all_energy_data,
        end_date if first_stat_time else None,
    )
    summary.track_range(batch_range_start, batch_range_end)
    return summary


def _determine_aggregation_period(
    days_back_from_reference: int, remaining_days: int
) -> tuple[EnergyPeriod, int]:
    """
    Determine the aggregation period and chunk size based on how far back in time.

    Uses dynamic aggregation:
    - Last 7 days: hourly aggregation for detail
    - 8-90 days ago: daily aggregation
    - 91-365 days ago: monthly aggregation
    - 366+ days ago: yearly aggregation

    Args:
        days_back_from_reference: Number of days back from the latest import horizon
        remaining_days: Number of remaining days to process

    Returns:
        Tuple of (period, chunk_days) where period is "Hour", "Day", "Month",
        or "Year"

    """
    if days_back_from_reference < HOURLY_AGGREGATION_MAX_DAYS:
        # Recent data: use hourly aggregation
        period = EnergyPeriod.HOUR
        chunk_days = min(
            HOURLY_AGGREGATION_MAX_DAYS - days_back_from_reference,
            remaining_days,
        )
    elif days_back_from_reference < DAILY_AGGREGATION_MAX_DAYS:
        # Medium range: use daily aggregation
        period = EnergyPeriod.DAY
        chunk_days = min(DAILY_AGGREGATION_CHUNK_DAYS, remaining_days)
    elif days_back_from_reference < MONTHLY_AGGREGATION_MAX_DAYS:
        # Older data: use monthly aggregation
        period = EnergyPeriod.MONTH
        chunk_days = min(MONTHLY_AGGREGATION_MAX_DAYS, remaining_days)
    else:
        # Very old data: use yearly aggregation to skip empty historical ranges fast
        period = EnergyPeriod.YEAR
        chunk_days = min(YEARLY_AGGREGATION_CHUNK_DAYS, remaining_days)

    return period, chunk_days


def _shift_hourly_buckets(
    buckets: list[EnergyMetric],
    chunk_start: dt_util.dt.datetime,
    bucket_offset: dt_util.dt.timedelta,
) -> list[EnergyMetric]:
    """
    Move hourly buckets to the hour they cover.

    TFT thermostats stamp an hourly bucket with the end of its hour (see
    energy_bucket_offset). Buckets that then fall before the chunk belong to
    the previous chunk and are dropped.
    """
    shifted = []
    for bucket in buckets:
        if bucket.start is None:
            shifted.append(bucket)
            continue
        start = bucket.start - bucket_offset
        if start >= chunk_start:
            shifted.append(dataclasses.replace(bucket, start=start))
    return shifted


async def _fetch_historical_energy_data(  # noqa: PLR0913, PLR0917
    client: FenixControlClient,
    installation_id: str,
    room_id: str,
    start_date: dt_util.dt.datetime,
    end_date: dt_util.dt.datetime,
    days_back: int,
    device_name: str,
    aggregation_reference_end_date: dt_util.dt.datetime | None = None,
    *,
    bucket_offset: dt_util.dt.timedelta = ENERGY_BUCKET_OFFSET,
) -> list[EnergyMetric]:
    """
    Fetch historical energy data with dynamic aggregation.

    Fetches data in chunks, using different aggregation periods based on age:
    - Recent data: hourly
    - Medium range: daily
    - Older data: monthly

    Args:
        client: FENIX Control client
        installation_id: Installation ID
        room_id: Room ID
        start_date: Start date for data fetch
        end_date: End date for data fetch
        days_back: Total days to import
        device_name: Device name for logging
        aggregation_reference_end_date: Horizon to measure data age from when
            choosing Hour/Day/Month/Year aggregation. Defaults to ``end_date``.
        bucket_offset: Stamp of an hourly bucket minus the start of the hour it
            covers (see ``energy_bucket_offset``).

    Returns:
        List of all fetched energy data points

    """
    _LOGGER.info(
        "Fetching historical energy data for '%s' (installation=%s, room=%s): "
        "%d days from %s to %s",
        device_name,
        installation_id,
        room_id,
        days_back,
        start_date.date(),
        end_date.date(),
    )

    all_energy_data: list[EnergyMetric] = []
    current_date = end_date
    remaining_days = days_back
    chunk_count = 0
    failed_chunks = 0
    aggregation_reference_end_date = aggregation_reference_end_date or end_date

    while remaining_days > 0 and current_date > start_date:
        chunk_count += 1

        # Determine period and chunk size based on how far back we are
        days_back_from_reference = (aggregation_reference_end_date - current_date).days
        period, chunk_days = _determine_aggregation_period(
            days_back_from_reference, remaining_days
        )

        # Calculate chunk boundaries
        chunk_end = current_date
        chunk_start = max(
            current_date - dt_util.dt.timedelta(days=chunk_days), start_date
        )

        _LOGGER.debug(
            "Fetching chunk %d for '%s': period=%s, range=%s to %s (%d days)",
            chunk_count,
            device_name,
            period,
            chunk_start.date(),
            chunk_end.date(),
            chunk_days,
        )

        # TFT hourly buckets are stamped with the end of their hour, and the
        # cloud leaves out the bucket stamped at the query's end: query
        # bucket_offset later to get the buckets covering the chunk.
        query_offset = (
            bucket_offset if period == EnergyPeriod.HOUR else dt_util.dt.timedelta(0)
        )
        try:
            energy_data = await client.get_room_energy(
                installation_id,
                room_id,
                chunk_start + query_offset,
                chunk_end + query_offset,
                period,
            )
            if period == EnergyPeriod.HOUR:
                energy_data = _shift_hourly_buckets(
                    energy_data, chunk_start, bucket_offset
                )
            if energy_data:
                all_energy_data.extend(energy_data)
                _LOGGER.debug(
                    "Successfully fetched chunk %d for '%s': %d data points "
                    "(%s aggregation)",
                    chunk_count,
                    device_name,
                    len(energy_data),
                    period,
                )
            else:
                _LOGGER.debug(
                    "No data returned for chunk %d for '%s': period %s to %s",
                    chunk_count,
                    device_name,
                    chunk_start.date(),
                    chunk_end.date(),
                )
        except FenixControlAuthError:
            # Credentials are broken for every chunk; stop and ask for reauth
            raise
        except FenixControlError as err:
            failed_chunks += 1
            _LOGGER.warning(
                "Failed to fetch chunk %d for '%s' (period=%s, range=%s to %s): %s",
                chunk_count,
                device_name,
                period,
                chunk_start.date(),
                chunk_end.date(),
                err,
            )

        # Move to next chunk
        current_date = chunk_start
        remaining_days -= chunk_days
        await asyncio.sleep(API_RATE_LIMIT_DELAY)

    _LOGGER.info(
        "Completed data fetch for '%s': %d total data points from %d chunks "
        "(%d successful, %d failed)",
        device_name,
        len(all_energy_data),
        chunk_count,
        chunk_count - failed_chunks,
        failed_chunks,
    )

    return all_energy_data


async def async_setup(hass: HomeAssistant, config: dict) -> bool:  # noqa: ARG001, PLR0915
    """Set up the Fenix TFT integration and register services."""

    async def async_set_holiday_schedule(call: ServiceCall) -> None:
        """Handle set_holiday_schedule service call."""
        entity_id = call.data[ATTR_ENTITY_ID]
        # Convert provided datetimes to local timezone expected by API
        start_date_input = call.data[ATTR_START_DATE]
        end_date_input = call.data[ATTR_END_DATE]

        # Treat naive datetimes as local, convert aware datetimes to local
        start_date = (
            start_date_input
            if start_date_input.tzinfo is None
            else dt_util.as_local(start_date_input)
        )
        end_date = (
            end_date_input
            if end_date_input.tzinfo is None
            else dt_util.as_local(end_date_input)
        )
        mode_name: str = call.data[ATTR_MODE]
        # Validate dates
        if end_date <= start_date:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="end_date_before_start",
            )

        # Get installation from entity
        config_entry, installation_id, installation_name = (
            _get_installation_from_entity(hass, entity_id)
        )

        if not config_entry:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entity_not_found",
                translation_placeholders={"entity_id": entity_id},
            )

        if not installation_id:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="installation_id_missing",
            )

        # Get mode code
        mode = HolidayMode(VALID_HOLIDAY_MODES[mode_name])

        # Call API
        client = config_entry.runtime_data["client"]
        try:
            await client.set_holiday_schedule(
                installation_id, start_date, end_date, mode
            )
        except FenixControlAuthError as err:
            config_entry.async_start_reauth(hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
            ) from err
        except FenixControlError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="api_error_set_holiday",
            ) from err

        # Wait for backend to process the holiday schedule change
        # The Fenix backend needs time to propagate changes to devices
        await asyncio.sleep(HOLIDAY_PROPAGATION_DELAY)

        # Refresh coordinator to reflect changes
        coordinator = config_entry.runtime_data["coordinator"]
        await coordinator.async_refresh()

        _LOGGER.info(
            "Holiday schedule set for installation %s (%s): %s to %s, mode %s",
            installation_name,
            installation_id,
            start_date,
            end_date,
            mode_name,
        )

    async def async_cancel_holiday_schedule(call: ServiceCall) -> None:
        """Handle cancel_holiday_schedule service call."""
        entity_id = call.data[ATTR_ENTITY_ID]

        # Get installation from entity
        config_entry, installation_id, installation_name = (
            _get_installation_from_entity(hass, entity_id)
        )

        if not config_entry:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entity_not_found",
                translation_placeholders={"entity_id": entity_id},
            )

        if not installation_id:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="installation_id_missing",
            )

        # Call API
        client = config_entry.runtime_data["client"]
        try:
            await client.cancel_holiday_schedule(installation_id)
        except FenixControlAuthError as err:
            config_entry.async_start_reauth(hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
            ) from err
        except FenixControlError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="api_error_cancel_holiday",
            ) from err

        # Wait for backend to process the cancellation
        # The Fenix backend needs time to propagate changes to devices
        await asyncio.sleep(HOLIDAY_PROPAGATION_DELAY)

        # Refresh coordinator to reflect changes
        coordinator = config_entry.runtime_data["coordinator"]
        await coordinator.async_refresh()

        _LOGGER.info(
            "Holiday schedule canceled for installation %s (%s)",
            installation_name,
            installation_id,
        )

    async def async_import_historical_statistics(
        call: ServiceCall,
    ) -> None:
        """Handle import_historical_statistics service call."""
        energy_entity_id = call.data[ATTR_ENERGY_ENTITY]
        days_back = call.data[ATTR_DAYS_BACK]
        import_all_history = call.data[ATTR_IMPORT_ALL_HISTORY]

        _LOGGER.info(
            "Historical import service called for entity '%s': %s",
            energy_entity_id,
            (
                "requesting all available history"
                if import_all_history
                else f"requesting {days_back} day(s) of data"
            ),
        )

        # Extract device context from entity
        config_entry, device_id, room_id, installation_id, device_data = (
            _get_device_context_from_entity(hass, energy_entity_id)
        )
        device_name = device_data.name or "Unknown Device"

        _LOGGER.debug(
            "Resolved device context for '%s': device_id=%s, room_id=%s, "
            "installation_id=%s",
            device_name,
            device_id,
            room_id,
            installation_id,
        )

        # For historical data, use external statistics to avoid interfering
        # with the main sensor entity
        clean_id = energy_entity_id.replace("sensor.", "")
        statistic_id = f"fenix_tft:{clean_id}_history"

        # Check if we have existing statistics in the external statistic
        first_stat_time = await get_first_statistic_time(hass, statistic_id)
        plan = _prepare_historical_import_plan(
            device_name,
            days_back,
            first_stat_time,
            import_all_history=import_all_history,
        )

        # Create start notification
        notification_id = f"fenix_import_{energy_entity_id.replace('.', '_')}"
        async_create(
            hass,
            _build_historical_import_start_message(device_name, plan, first_stat_time),
            title="FENIX Control Historical Import",
            notification_id=notification_id,
        )

        client = config_entry.runtime_data["client"]
        coordinator = config_entry.runtime_data["coordinator"]
        bucket_offset = energy_bucket_offset(
            device.model
            for device in coordinator.data.devices.values()
            if (device.installation_id, device.room_id) == (installation_id, room_id)
        )

        try:
            # Get entity friendly name from state which includes device name
            energy_state = hass.states.get(energy_entity_id)
            energy_entity_name = (
                energy_state.name
                if energy_state
                else energy_entity_id.replace("_", " ").title()
            )
            energy_metadata = create_energy_statistic_metadata(
                energy_entity_id, energy_entity_name
            )

            if import_all_history:
                summary = await _import_full_history_statistics(
                    hass,
                    client,
                    energy_entity_id,
                    energy_metadata,
                    statistic_id,
                    installation_id,
                    room_id,
                    device_name,
                    plan.end_date,
                    first_stat_time,
                    bucket_offset=bucket_offset,
                )
            else:
                start_date, end_date, days_to_import = plan.fixed_range()
                summary = await _import_fixed_range_statistics(
                    hass,
                    client,
                    energy_entity_id,
                    energy_metadata,
                    statistic_id,
                    installation_id,
                    room_id,
                    device_name,
                    start_date,
                    end_date,
                    days_to_import,
                    first_stat_time,
                    bucket_offset=bucket_offset,
                )

            # Success notification
            async_create(
                hass,
                _build_historical_import_success_message(
                    device_name, statistic_id, summary
                ),
                title="FENIX Control Historical Import Complete",
                notification_id=notification_id,
            )

            _LOGGER.info(
                "Historical import completed successfully for '%s': %d raw point(s), "
                "%d statistic(s), %d batch(es)",
                device_name,
                summary.imported_raw_points,
                summary.imported_stat_count,
                summary.imported_batches,
            )

        except FenixControlAuthError as err:
            _LOGGER.warning(
                "Historical data import for '%s' stopped: authentication failed",
                device_name,
            )
            async_create(
                hass,
                f"Failed to import historical data for {device_name}: "
                "authentication with the FENIX cloud failed. "
                "Please reauthenticate the integration.",
                title="FENIX Control Historical Import Failed",
                notification_id=notification_id,
            )
            config_entry.async_start_reauth(hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
            ) from err
        except (FenixControlError, ServiceValidationError) as err:
            # Surface validation and API errors via notification before re-raising
            _LOGGER.exception(
                "Validation/API error during historical data import for '%s' "
                "(entity: %s)",
                device_name,
                energy_entity_id,
            )
            error_msg = f"Failed to import historical data for {device_name}: {err}"
            async_create(
                hass,
                error_msg,
                title="FENIX Control Historical Import Failed",
                notification_id=notification_id,
            )
            raise
        except Exception as err:
            _LOGGER.exception(
                "Unexpected error during historical data import for '%s' (entity: %s)",
                device_name,
                energy_entity_id,
            )
            error_msg = f"Failed to import historical data for {device_name}: {err}"
            async_create(
                hass,
                error_msg,
                title="FENIX Control Historical Import Failed",
                notification_id=notification_id,
            )
            raise HomeAssistantError(error_msg) from err

    # Register services
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_HOLIDAY_SCHEDULE,
        async_set_holiday_schedule,
        schema=SET_HOLIDAY_SCHEDULE_SCHEMA,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_CANCEL_HOLIDAY_SCHEDULE,
        async_cancel_holiday_schedule,
        schema=CANCEL_HOLIDAY_SCHEDULE_SCHEMA,
    )

    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_HISTORICAL_STATISTICS,
        async_import_historical_statistics,
        schema=SERVICE_IMPORT_HISTORICAL_STATISTICS_SCHEMA,
    )

    return True


async def async_migrate_entry(_hass: HomeAssistant, config_entry: ConfigEntry) -> bool:
    """Migrate a config entry to the current version."""
    _LOGGER.debug(
        "Migrating config entry from version %s.%s",
        config_entry.version,
        config_entry.minor_version,
    )

    if config_entry.version > 1:
        _LOGGER.error(
            "Cannot migrate config entry: unknown version %s", config_entry.version
        )
        return False

    # Version 1 is the current version — nothing to migrate yet.
    # Future migrations will be added here as additional elif branches.
    _LOGGER.debug("Config entry migration complete (already at current version)")
    return True


async def async_remove_config_entry_device(
    _hass: HomeAssistant,
    config_entry: FenixTFTConfigEntry,
    device_entry: dr.DeviceEntry,
) -> bool:
    """
    Allow removal of an individual thermostat device from this config entry.

    Returns True if the device can safely be removed (it is no longer present
    in the coordinator data, i.e., it was deleted from the Fenix account).
    Returns False if the device is still active, preventing accidental removal.
    """
    runtime_data = getattr(config_entry, "runtime_data", None)
    if not runtime_data:
        return True
    coordinator = (
        runtime_data.get("coordinator") if isinstance(runtime_data, dict) else None
    )
    if not coordinator or not coordinator.data:
        return True
    # A device still active in the account must not be removed
    return not any(
        (DOMAIN, device_id) in device_entry.identifiers
        for device_id in coordinator.data.devices
    )


async def async_setup_entry(hass: HomeAssistant, entry: FenixTFTConfigEntry) -> bool:
    """Set up Fenix TFT from a config entry."""
    # A dedicated session keeps the identity server's login cookies away from
    # other config entries and integrations.
    session = async_create_clientsession(hass)
    auth = PasswordAuth(session, entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD])
    client = FenixControlClient(auth)

    coordinator = FenixTFTCoordinator(
        hass=hass,
        client=client,
        config_entry=entry,
    )

    await coordinator.async_config_entry_first_refresh()

    # Use runtime_data for Platinum quality scale compliance
    entry.runtime_data = FenixTFTRuntimeData(
        client=client,
        coordinator=coordinator,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FenixTFTConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        # Remove runtime_data on unload
        entry.runtime_data = None
    return unload_ok
