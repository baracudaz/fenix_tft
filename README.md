![Installations](https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=Installations&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.fenix_tft.total)
![GitHub release (latest SemVer including pre-releases)](https://img.shields.io/github/v/release/fenix-group-cz/fenix-control?include_prereleases)
![Lint](https://img.shields.io/github/actions/workflow/status/fenix-group-cz/fenix-control/lint.yml?label=lint)
![Validate](https://img.shields.io/github/actions/workflow/status/fenix-group-cz/fenix-control/validate.yml?label=validate)
![CodeQL](https://img.shields.io/github/actions/workflow/status/fenix-group-cz/fenix-control/codeql.yml?label=codeql)

# FENIX TFT WiFi Home Assistant Integration

Home Assistant integration for FENIX Wi-Fi thermostats: the [TFT Wi-Fi](https://www.fenixgroup.cz/en/products/thermostat-fenix-tft-wifi), the TFT Wi-Fi RF and the WiFi Box. It connects to the same FENIX cloud account as the FENIX Control app and is installed from the Home Assistant Marketplace.

The integration is developed together with FENIX, the maker of the thermostats, and this repository is hosted in the FENIX organization on GitHub.

**🏠 Smart Thermostat Control** **⚡ Energy Monitoring** **🌡️ Multi-Sensor Support** **📊 Energy Dashboard**

## Screenshots

The thermostat card in Home Assistant:

<p float="left">
  <img src="artifacts/screenshots/thermostat-manual.png" width="32%" />
  <img src="artifacts/screenshots/thermostat-auto.png" width="32%" />
  <img src="artifacts/screenshots/thermostat-off.png" width="32%" />
</p>

## Project status

- **Developed with FENIX**: The integration started as a community project. Since October 2026 it has been developed in cooperation with [FENIX Trading s.r.o.](https://www.fenixgroup.cz/en/), which provides technical support, documentation and test devices. In December 2026 the repository moved from `baracudaz/fenix_tft` to the FENIX organization on GitHub; the old address redirects, and existing installations keep receiving updates.
- **Home Assistant Marketplace**: The integration is installed from the Marketplace built into Home Assistant, see [Installation](#installation).
- **Support**: Report problems and ask for features in this repository's [issue tracker](https://github.com/fenix-group-cz/fenix-control/issues).

## Features

- **Climate Control**: Temperature control (in the range each thermostat accepts, usually 5–35 °C; 0.5 °C steps), heating modes (Off, Manual, Program) and the Defrost and Boost presets, heating state
- **Energy Monitoring**: Hourly energy per room for the Home Assistant Energy Dashboard, and a daily consumption sensor
- **Holiday Mode**: Set and cancel holiday schedules with automatic control locking during holidays
- **Multi-Sensor Support**: Room/floor temperatures, target temperature, HVAC status, connectivity, energy, holiday state & end timestamp
- **Multi-Device**: All thermostats of your FENIX account, across rooms and installations
- **Reconfigure**: Update credentials without removing and re-adding the integration
- **Diagnostics**: Built-in diagnostics panel for troubleshooting (redacts sensitive data)
- **Repair Issues**: Automatic repair notification after repeated cloud connectivity failures
- **API Resilience**: Automatic retry with exponential backoff for transient server errors
- **Energy Import Deduplication**: Re-import aware historical import that backfills only missing older periods to prevent duplicate statistics and double-counting

### 💡 Contributing

Issues and pull requests are welcome: testing on your devices, translations, documentation and feature requests.

## Development

### Prerequisites

- Python 3.14+
- Docker + Docker Compose (optional, for running Home Assistant in a container instead of a local `.venv`)

### Quick start

```bash
make install  # Create .venv and install all dependencies
make develop  # Start Home Assistant dev server (opens browser automatically)
```

Alternatively, run Home Assistant in Docker via `docker-compose.yml`:

```bash
make docker-up    # Start Home Assistant, opens http://localhost:8123, then follows logs
make docker-down  # Stop and remove the container
```

### Common tasks

| Command | Description |
| --------- | ------------- |
| `make install` | Create `.venv` and install all dependencies (incl. test extras) |
| `make develop` | Start HA dev server from `.venv`, opens `http://localhost:8123` |
| `make docker-up` | Start Home Assistant in Docker via `docker-compose.yml`, opens browser, follows logs |
| `make docker-down` | Stop and remove the Docker container |
| `make docker-logs` | Re-attach to follow Home Assistant container logs |
| `make docker-restart` | Restart the container, then follow recent logs |
| `make lint` | Format and lint code with Ruff |
| `make test` | Run all tests |
| `make translations` | Check translation files against `translations/en.json` |
| `make clean` | Remove cache files and build artifacts |

### Translations

This integration follows the Home Assistant custom integration translation model.

- `custom_components/fenix_tft/translations/en.json` is the English source used by Home Assistant at runtime
- Additional locale files in `custom_components/fenix_tft/translations/` should stay aligned with `en.json`
- `make translations` runs the repository check script and reports missing or extra translation keys

## Getting started

### Login credentials

To use this integration, you only need your **FENIX account email and password**.  

### Installation

#### Home Assistant 2026.11 and newer: Marketplace

Since 2026.11, HACS is built into Home Assistant as the **Marketplace**, and HACS can no longer be installed on its own. This integration is in the Marketplace catalog. The button opens it there:

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=baracudaz&repository=fenix_tft)

Or find it by hand:

1. Go to **Settings → Marketplace**. The first time, accept the warning about community content.
2. Search for **Fenix TFT WiFi Thermostat**.
3. Open it in the list and install it.
4. Set up the integration in the dialog that opens, with your **email** and **password**. If you close it, or the Marketplace asks you to restart first, add it later via **Settings → Devices & Services → Add Integration**.

If you installed this integration with HACS before 2026.11, there's nothing to do: Home Assistant moves it into the Marketplace, where updates now show up.

#### Home Assistant 2026.10 and older: HACS

Releases after 1.6.3 need Home Assistant 2026.11 or newer. On older versions, HACS can install up to 1.6.3.

The integration is in the HACS catalog. The button opens it in HACS:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=baracudaz&repository=fenix_tft&category=integration)

Or find it by hand:

1. Open [HACS](https://www.hacs.xyz) in your Home Assistant instance.
2. Search for **Fenix TFT** and install it.
3. Restart Home Assistant.
4. Add the integration via **Settings → Devices & Services → Add Integration** and provide your **email** and **password**.

> **Note:** This is an integration, not an app (add-on). Install it from the **Marketplace** or **HACS**. Adding this repository in the app or add-on store shows "not a valid add-on repository".

#### Manual installation

1. Clone this repository into your Home Assistant `custom_components` folder:

    ```bash
    git clone https://github.com/fenix-group-cz/fenix-control.git custom_components/fenix_tft
    ```

2. Restart Home Assistant.
3. Add the integration via **Settings → Devices & Services → Add Integration** and provide your **email** and **password**.

### Configuration

- During setup, you will be prompted for your **email** and **password** used in the FENIX Control app.
- The integration will take care of acquiring and refreshing tokens automatically in the background.

## Services

The integration provides three services for managing holiday schedules and importing historical energy data.

### `fenix_tft.set_holiday_schedule`

Set a holiday schedule for all thermostats in the installation. This overrides the normal weekly program for the specified period.

**Parameters:**

- `entity_id` (required): Any thermostat entity from the installation (schedule applies to all thermostats sharing its installation)
- `start_date` (required): When the holiday schedule should start
- `end_date` (required): When the holiday schedule should end

TFT thermostats round the start and end down to the full hour: a holiday from 15:25 to 17:23 runs from 15:00 to 17:00. The WiFi Box keeps the exact times.

- `mode` (required): Heating mode during the holiday period
  - `off`: Turn heating off completely
  - `reduce`: Eco/reduced temperature mode
  - `defrost`: Defrost mode (frost protection)
  - `sunday`: Use Sunday schedule

**Example automation:**

```yaml
automation:
  - alias: "Set vacation mode"
    trigger:
      - platform: calendar
        entity_id: calendar.vacation
        event: start
    action:
      - service: fenix_tft.set_holiday_schedule
        data:
          entity_id: climate.your_thermostat
          start_date: "{{ now() }}"
          end_date: "{{ states('calendar.vacation').as_datetime }}"
          mode: "reduce"
```

### `fenix_tft.cancel_holiday_schedule`

Cancel the active or scheduled holiday, returning all thermostats to their normal weekly program.

**Parameters:**

- `entity_id` (required): Any thermostat entity from the installation (cancellation applies installation-wide)

**Example automation:**

```yaml
automation:
  - alias: "Cancel vacation mode when home"
    trigger:
      - platform: state
        entity_id: person.john
        to: "home"
    action:
      - service: fenix_tft.cancel_holiday_schedule
        data:
          entity_id: climate.your_thermostat
```

**Note:** Holiday schedules apply to all thermostats in an installation (all devices in your home). During an active holiday period, thermostat controls are automatically locked to prevent conflicts.

### `fenix_tft.import_historical_statistics`

Import historical energy consumption data as external statistics. This service intelligently detects existing data and backfills only older data to prevent duplicates and double-counting. Data is imported as a separate external statistic (e.g., `fenix_tft:bedroom_daily_energy_consumption_history`) to avoid interfering with the main sensor's current data.

**Smart Aggregation:** The service automatically uses the optimal data granularity:

- **Hourly data** for the most recent 7 days
- **Daily data** for 8-90 days back
- **Monthly data** for 91+ days back

**Parameters:**

- `energy_entity` (required): Energy sensor to import data for (e.g., `sensor.bedroom_daily_energy_consumption`)
- `days_back` (optional): Number of days of historical data to import (1-365). Ignored when `import_all_history: true`
- `import_all_history` (optional): Import all available historical data in progressive yearly batches instead of a fixed day range

**Behavior:**

- If no statistics exist: Imports data starting from the requested number of days ago, ending at midnight of today (start of current day in your timezone) to avoid overlap with today's sensor data
- If statistics exist: Detects the first recorded data point and imports the requested number of days ending at midnight of the day when existing data begins, ensuring no overlap
- Example: If data exists from Oct 25 10:00 and you request 30 days, it imports Sept 25 00:00 to Oct 25 00:00 (midnight boundaries)
- If `import_all_history` is enabled: Walks backwards in yearly batches, prepending older statistics and rebasing later cumulative sums so the imported history stays continuous

**Example service call:**

```yaml
service: fenix_tft.import_historical_statistics
data:
  energy_entity: sensor.bedroom_daily_energy_consumption
  days_back: 30
```

**Example full-history import:**

```yaml
service: fenix_tft.import_historical_statistics
data:
  energy_entity: sensor.bedroom_daily_energy_consumption
  import_all_history: true
```

**Use cases:**

- Initial setup: Import historical data to populate the Energy Dashboard
- Data gaps: Backfill missing periods after connectivity issues
- Migration: Import data when moving from another system

**Note:** Imported data appears as a separate external statistic (e.g., `fenix_tft:bedroom_daily_energy_consumption_history`) that can be added to the Energy Dashboard. This keeps historical imports separate from the main sensor's current data. The service maintains cumulative sum continuity and aligns with Home Assistant's hourly statistic buckets to prevent double-counting. Hourly data is booked in the hour it covers: TFT thermostats stamp each hourly bucket with the end of its hour, so the import moves it one hour back (WiFi Box buckets are stamped with the start of the hour and stay).

## Sensors

Each thermostat provides a set of sensors you can use in dashboards, automations, and energy tracking:

| Sensor | Description |
| -------- | ------------- |
| `*_ambient_temperature` | Current room temperature (°C). |
| `*_floor_temperature` | Floor probe temperature (°C). Only if the thermostat reports one; TFT Wi-Fi thermostats currently don't ([#183](https://github.com/fenix-group-cz/fenix-control/issues/183)). |
| `*_target_temperature` | Target temperature (°C). |
| `*_hvac_state` | Heating state: `heating`, `idle`, `off`. |
| `*_connectivity_status` | `connected` / `disconnected`. |
| `*_daily_energy_consumption` | Accumulated energy for today (Wh). |
| `*_holiday_mode` | Display name of the current holiday mode or `None`. Includes rich attributes. |
| `*_holiday_schedule_until` | Timestamp when the holiday ends (if active). |

## Energy in the Energy Dashboard

The FENIX cloud reports energy per room as hourly buckets. A bucket is published
about 1.5–2 hours after its hour ends. TFT thermostats stamp it with the end of the
hour it covers, the WiFi Box with the start. Two sources are available:

- **"<installation> <room> energy (hourly)"** (external statistic
  `fenix_tft:energy_<room id>`, recommended): each bucket is booked in the hour it
  covers, so the Energy Dashboard matches a grid meter hour by hour. The last
  hours fill in as their buckets arrive, including after midnight. There is one
  statistic per room, even if the room has several thermostats. In the statistic
  ID the room ID is lower-case with underscores instead of hyphens, for example
  `fenix_tft:energy_1a2b3c4d_5e6f_7a8b_9c0d_1e2f3a4b5c6d`.
- `*_daily_energy_consumption`: the energy used since midnight, restarts at
  midnight. It shows energy about two hours late and misses the last evening hours,
  whose buckets are published after midnight. If a room has several thermostats,
  each one reports the room's energy.

Add only one source per room to the Energy Dashboard. Don't combine the hourly
statistic with a "(History)" statistic from `import_historical_statistics` for the
same room and period; the overlapping hours would be counted twice.

## Energy is calculated, not measured

The thermostat has no power meter. The cloud's energy is the time the heating relay
was on multiplied by the heater power configured on the thermostat. It can differ
from your electricity meter:

- **Heater power setting**: if the configured power (often a default of 1 kW)
  is higher or lower than the real power of the heating mat or cable, every
  hour is off by the same ratio. Set the installed power of the mat or cable on
  the thermostat itself (Settings (gear) → Statistics → Heating power; the
  TFT Wi-Fi RF has separate levels for its wired and RF outputs). It can't be
  changed from Home Assistant.
- **Tariffs with ripple control (HDO)**: on direct-heating tariffs the
  distributor switches the heating circuits off for a few hours a day. The
  thermostat has no input for the blocking signal. It's usually wired so that
  HDO switches it off together with the heating, and then nothing is counted.
  If the thermostat stays powered during blocking, it keeps counting while the
  room cools, so energy is reported for hours in which the heater got no
  current ([#179](https://github.com/fenix-group-cz/fenix-control/issues/179)).

The integration shows the energy as the cloud reports it and doesn't correct it.

## Known limitations

These come from what the FENIX cloud reports, so the integration can't show or change them:

- **Floor temperature:** not reported for TFT Wi-Fi thermostats, even with a floor probe connected ([#183](https://github.com/fenix-group-cz/fenix-control/issues/183)).
- **Open-window detection and the floor temperature limit** (warning triangle on the display) are not reported. When the thermostat stops heating because of an open window or the floor limit, it looks the same as a thermostat that has reached its target.
- **Professional Mode** (touchscreen lock) is not reported. Commands from Home Assistant still work while it's on.
- **Other settings made on the thermostat** (Boost duration, heater power) can't be changed from Home Assistant. The Defrost and Boost temperatures can: change the target while the thermostat is in Defrost or Boost.

## Product information

- [FENIX TFT Wi-Fi thermostat product page](https://www.fenixgroup.cz/en/products/thermostat-fenix-tft-wifi)
- [FENIX Control app on Apple App Store](https://apps.apple.com/ch/app/fenix-control/id1474206689?l=en-GB)
- [FENIX Control app on Google Play](https://play.google.com/store/apps/details?id=com.Fenix.TftWifi.Mobile)

---

Maintained by [@baracudaz](https://github.com/baracudaz) in cooperation with FENIX.
