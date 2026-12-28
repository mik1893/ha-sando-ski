# San Domenico Ski for Home Assistant

A HACS-compatible custom integration that brings the live **lift**, **slope** and
**weather / snow** status of [San Domenico Ski](https://www.san-domenico.com)
(San Domenico di Varzo, VB, Italy) into Home Assistant.

Data is read from the resort's public live pages (server-rendered HTML, no API key):

| Data | Page |
| --- | --- |
| Lifts, slopes, snowpark | <https://www.san-domenico.com/en/winter/info-live/plant-situation/> |
| Current weather, snow depths, 3-day forecast | <https://www.san-domenico.com/en/winter/info-live/weather/> |

Open/closed is determined from the colour of the status dot next to each row
(green = open, red = closed), which is language-independent; the status text is
used only as a fallback. Requests add a cache-busting query parameter because the
site's proxy cache can serve stale copies.

## Installation

### HACS (custom repository)

1. In HACS open the three-dot menu → **Custom repositories**.
2. Add `https://github.com/mik1893/ha-sando-ski`, category **Integration**.
3. Install **San Domenico Ski** and restart Home Assistant.

### Manual

Copy `custom_components/san_domenico_ski` into the `custom_components` folder of
your Home Assistant configuration directory and restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration**.
2. Search for **San Domenico Ski**.
3. Optionally change the update interval (default 15 minutes, allowed 5–180).

The interval can be changed later via **Configure** on the integration.
Only one instance can be added.

## Devices and entities

### Device: San Domenico Ski - Lifts

| Entity | Description |
| --- | --- |
| `binary_sensor.*` per lift (6) | `on` = open, `off` = closed. Attributes: `status`, `status_text`, `lift_type` (gondola / chairlift / magic carpet), `vertical_drop_m` |
| Lifts open | Number of open lifts. Attributes: `site_summary`, lists of `open`, `closed`, `unknown` lifts |
| Lifts total | Total number of lifts (disabled by default) |
| Lifts open percentage | Share of open lifts |

### Device: San Domenico Ski - Slopes

| Entity | Description |
| --- | --- |
| `binary_sensor.*` per slope (18) | `on` = open, `off` = closed. Attributes: `status`, `status_text`, `difficulty` (blue / red / black), `vertical_drop_m` |
| Snowpark | `on` = open, `off` = closed |
| Slopes open | Number of open slopes. Attributes: `site_summary`, `open`, `closed`, `unknown`, `by_difficulty` |
| Slopes total | Total number of slopes (disabled by default) |
| Slopes open percentage | Share of open slopes |

### Device: San Domenico Ski - Weather

| Entity | Unit | Description |
| --- | --- | --- |
| Temperature | °C | Current temperature at Alpe Ciamporino |
| Wind speed | km/h | Current wind speed |
| Precipitation | mm | Current precipitation |
| Weather condition | – | Current condition from the site icon (Clear, Partly cloudy, Snow, …). Attributes: `location`, `icon`, `ha_condition` |
| Snow depth San Domenico / Ciamporino / Dosso | cm | Snow report |
| Forecast | – | Condition of the next forecast period; attribute `forecast` lists all periods (date, morning/afternoon/evening, condition, temperature, wind, precipitation) |
| Last update | timestamp | Time of the last successful fetch; attributes include the opening dates/hours text (disabled by default) |

Lifts and slopes that appear on the site later are added automatically.

## Notes

* The site's overview line (e.g. "Ski Slopes 12/18 Open") can disagree with the
  individual rows; the integration counts the individual rows and exposes the
  site's own text as the `site_summary` attribute.
* The site does not publish slope lengths, only the vertical drop.
* The footer "Weather Forecast" widget on the site currently shows
  "API key is not valid"; the weather page itself is unaffected.

## Development / tests

```bash
uv venv .venv
uv pip install --python .venv/bin/python homeassistant==2025.1.4 pytest pytest-asyncio pytest-homeassistant-custom-component
.venv/bin/python -m pytest -q tests                 # offline tests (fixtures)
.venv/bin/python -m pytest -q -s tests/test_live_ha.py --live   # live, inside HA test harness
.venv/bin/python scripts_live_check.py              # live fetch summary
```
