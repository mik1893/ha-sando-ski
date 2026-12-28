"""Async client and HTML parsers for the San Domenico Ski live pages.

The resort publishes its lift/slope status and its weather/snow bulletin as
server-rendered WordPress (Elementor + JetEngine) pages. There is no public
JSON API, so this module fetches the English pages and parses the HTML.

Status is read primarily from the colour of the status dot next to each row
(green #52C032 = open, red #E50A44 = closed), because the dot colour is
language independent and the translated status text on some language versions
is wrong (the French page labels closed slopes "Ouvert"). The status text is
only used as a fallback when the colour cannot be determined.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import aiohttp
from bs4 import BeautifulSoup, Tag

from .const import PLANT_URL, REQUEST_TIMEOUT, WEATHER_URL

_LOGGER = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) HomeAssistant-SanDomenicoSki/1.0 "
    "(+https://github.com/mik1893/ha-sando-ski)"
)

STATUS_OPEN = "open"
STATUS_CLOSED = "closed"
STATUS_UNKNOWN = "unknown"

# Status dot colours used by the site.
_OPEN_COLORS = {"#52c032", "#00a651", "#2ecc40", "green"}
_CLOSED_COLORS = {"#e50a44", "#ff0000", "#d0021b", "red"}

_OPEN_WORDS = {
    "open",
    "opened",
    "aperto",
    "aperta",
    "aperti",
    "aperte",
    "offen",
    "geoffnet",
    "geöffnet",
    "ouvert",
    "ouverte",
    "ouverts",
    "ouvertes",
}
_CLOSED_WORDS = {
    "closed",
    "chiuso",
    "chiusa",
    "chiusi",
    "chiuse",
    "geschlossen",
    "ferme",
    "fermé",
    "fermee",
    "fermée",
    "fermes",
    "fermés",
    "fermees",
    "fermées",
}

# Slope difficulty is shown as a coloured circle in the "Type" column.
_DIFFICULTY_COLORS = {
    "black": "black",
    "#000": "black",
    "#000000": "black",
    "#cd0000": "red",
    "#ff0000": "red",
    "#e30613": "red",
    "#0076ff": "blue",
    "#0000ff": "blue",
    "#1d4ed8": "blue",
}

# Lift type icons: the SVG <title> is the same in every language.
_LIFT_TYPE_BY_ICON = {
    "artboard": "gondola",
    "artboard copy": "chairlift",
    "artboard copy 3": "magic carpet",
}
# Fallback based on the lift code prefix (GBK = gondola, C.. / SBK = chairlift).
_LIFT_TYPE_BY_CODE = (
    (re.compile(r"^gbk", re.IGNORECASE), "gondola"),
    (re.compile(r"^(cf|cd|sbk|csk|clk)", re.IGNORECASE), "chairlift"),
    (
        re.compile(r"magic carpet|tappeto|tapis|f[oö]rderband", re.IGNORECASE),
        "magic carpet",
    ),
)

# Weather icon file names -> (human readable condition, HA weather condition).
_WEATHER_ICONS: dict[str, tuple[str, str]] = {
    "sereno": ("Clear", "sunny"),
    "poco-nuvoloso": ("Partly cloudy", "partlycloudy"),
    "nuvoloso": ("Cloudy", "cloudy"),
    "molto-nuvoloso": ("Cloudy", "cloudy"),
    "coperto": ("Overcast", "cloudy"),
    "nebbia": ("Fog", "fog"),
    "pioggia-debole": ("Light rain", "rainy"),
    "pioggia": ("Rain", "rainy"),
    "rovesci": ("Showers", "pouring"),
    "temporale": ("Thunderstorm", "lightning-rainy"),
    "neve-debole": ("Light snow", "snowy"),
    "neve": ("Snow", "snowy"),
    "nevicata": ("Snow", "snowy"),
    "pioggia-neve": ("Sleet", "snowy-rainy"),
    "vento": ("Windy", "windy"),
    "sereno-notte": ("Clear (night)", "clear-night"),
}

_PERIODS = {
    "morning": "morning",
    "mattina": "morning",
    "morgen": "morning",
    "matin": "morning",
    "afternoon": "afternoon",
    "pomeriggio": "afternoon",
    "nachmittag": "afternoon",
    "apres-midi": "afternoon",
    "après-midi": "afternoon",
    "evening": "evening",
    "sera": "evening",
    "abend": "evening",
    "soir": "evening",
    "night": "night",
    "notte": "night",
    "nacht": "night",
    "nuit": "night",
}

_MONTHS = {
    m: i
    for i, names in enumerate(
        [
            ("january", "gennaio", "januar", "janvier"),
            ("february", "febbraio", "februar", "fevrier", "février"),
            ("march", "marzo", "marz", "märz", "mars"),
            ("april", "aprile", "avril"),
            ("may", "maggio", "mai"),
            ("june", "giugno", "juni", "juin"),
            ("july", "luglio", "juli", "juillet"),
            ("august", "agosto", "aout", "août"),
            ("september", "settembre", "septembre"),
            ("october", "ottobre", "oktober", "octobre"),
            ("november", "novembre"),
            ("december", "dicembre", "dezember", "decembre", "décembre"),
        ],
        start=1,
    )
    for m in names
}

_SNOW_LOCATIONS = {
    "san domenico": "san_domenico",
    "paese": "san_domenico",
    "village": "san_domenico",
    "ciamporino": "ciamporino",
    "alpe ciamporino": "ciamporino",
    "dosso": "dosso",
}

_DATE_RE = re.compile(r"(\d{1,2})\.?\s+([A-Za-zÀ-ÿ]+)\s+(\d{4})")
_NUM_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)?")
_FRACTION_RE = re.compile(r"(\d+)\s*/\s*(\d+)")
_ICON_COLOR_RE = re.compile(
    r"\.elementor-element-([0-9a-zA-Z]+)\s+\.jet-table__body-cell\s+"
    r"\.jet-table__cell-icon\s*\{[^}]*?color\s*:\s*([^;}]+)"
)
_MASK_URL_RE = re.compile(r"mask-image\s*:\s*url\(\s*['\"]?([^)'\"]+)")


class SanDomenicoError(Exception):
    """Base error for the San Domenico client."""


class SanDomenicoConnectionError(SanDomenicoError):
    """Raised when the website cannot be reached."""


class SanDomenicoParseError(SanDomenicoError):
    """Raised when the page structure is not recognised."""


@dataclass
class Facility:
    """A lift, slope or the snowpark."""

    key: str
    name: str
    kind: str  # "lift" | "slope" | "snowpark"
    status: str  # open | closed | unknown
    status_text: str | None = None
    status_color: str | None = None
    facility_type: str | None = None  # lift type or slope difficulty
    vertical_drop_m: int | None = None
    icon: str | None = None

    @property
    def is_open(self) -> bool | None:
        """True if open, False if closed, None if unknown."""
        if self.status == STATUS_OPEN:
            return True
        if self.status == STATUS_CLOSED:
            return False
        return None


@dataclass
class ForecastPeriod:
    """One forecast period (morning / afternoon / evening) of one day."""

    date: str | None
    date_text: str | None
    period: str
    condition: str | None
    condition_icon: str | None
    temperature: float | None
    wind_kmh: float | None
    precipitation_mm: float | None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serialisable representation."""
        return {
            "date": self.date,
            "date_text": self.date_text,
            "period": self.period,
            "condition": self.condition,
            "temperature": self.temperature,
            "wind_kmh": self.wind_kmh,
            "precipitation_mm": self.precipitation_mm,
        }


@dataclass
class Weather:
    """Current weather and snow report."""

    temperature: float | None = None
    wind_kmh: float | None = None
    precipitation_mm: float | None = None
    condition: str | None = None
    condition_icon: str | None = None
    ha_condition: str | None = None
    location: str | None = None
    snow_depth_cm: dict[str, int | None] = field(default_factory=dict)
    forecast: list[ForecastPeriod] = field(default_factory=list)


@dataclass
class SanDomenicoData:
    """Everything fetched in one update."""

    lifts: list[Facility] = field(default_factory=list)
    slopes: list[Facility] = field(default_factory=list)
    snowpark: Facility | None = None
    overview: dict[str, str] = field(default_factory=dict)
    opening_info: list[str] = field(default_factory=list)
    weather: Weather = field(default_factory=Weather)
    fetched_at: datetime | None = None
    plant_last_modified: str | None = None
    weather_last_modified: str | None = None

    def facility(self, kind: str, key: str) -> Facility | None:
        """Look up a lift/slope/snowpark by key."""
        if kind == "snowpark":
            return self.snowpark
        items = self.lifts if kind == "lift" else self.slopes
        return next((f for f in items if f.key == key), None)


# --------------------------------------------------------------------------- utils


def slugify(value: str) -> str:
    """Return a stable ascii slug for entity unique ids."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_")
    return value.lower() or "unknown"


def _clean(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _to_float(text: str | None) -> float | None:
    if not text:
        return None
    m = _NUM_RE.search(text.replace("\u2212", "-"))
    if not m:
        return None
    try:
        return float(m.group(0).replace(",", "."))
    except ValueError:
        return None


def _to_int(text: str | None) -> int | None:
    val = _to_float(text)
    return None if val is None else round(val)


def _status_from_color(color: str | None) -> str | None:
    if not color:
        return None
    c = color.strip().lower()
    if c in _OPEN_COLORS:
        return STATUS_OPEN
    if c in _CLOSED_COLORS:
        return STATUS_CLOSED
    return None


def _status_from_text(text: str | None) -> str | None:
    if not text:
        return None
    words = re.findall(r"[a-zà-ÿ]+", text.lower())
    if any(w in _CLOSED_WORDS for w in words):
        return STATUS_CLOSED
    if any(w in _OPEN_WORDS for w in words):
        return STATUS_OPEN
    return None


def _icon_colors(html: str) -> dict[str, str]:
    """Map Elementor widget ids to the colour of their status dot."""
    return {wid: color.strip() for wid, color in _ICON_COLOR_RE.findall(html)}


def _widget_id(table: Tag) -> str | None:
    parent = table.find_parent(attrs={"data-id": True})
    return parent.get("data-id") if parent else None


def _mask_icon(tag: Tag | None) -> str | None:
    """Return the icon file stem (e.g. 'sereno') from a CSS mask-image span."""
    if tag is None:
        return None
    m = _MASK_URL_RE.search(tag.get("style", "") or "")
    if not m:
        return None
    name = m.group(1).rsplit("/", 1)[-1]
    return re.sub(r"\.svg.*$", "", name).lower() or None


def _parse_date(text: str | None) -> str | None:
    if not text:
        return None
    m = _DATE_RE.search(text)
    if not m:
        return None
    month = _MONTHS.get(m.group(2).lower())
    if not month:
        return None
    try:
        return datetime(int(m.group(3)), month, int(m.group(1))).date().isoformat()
    except ValueError:
        return None


# --------------------------------------------------------------------------- plant page


def _table_rows(table: Tag) -> list[list[Tag]]:
    rows = []
    for tr in table.select("tr"):
        cells = tr.find_all(["td", "th"], recursive=False)
        if cells:
            rows.append(cells)
    return rows


def _lift_type(name: str, icon_title: str | None) -> str | None:
    if icon_title:
        mapped = _LIFT_TYPE_BY_ICON.get(icon_title.strip().lower())
        if mapped:
            return mapped
    for pattern, mapped in _LIFT_TYPE_BY_CODE:
        if pattern.search(name):
            return mapped
    return None


def _slope_difficulty(type_cell: Tag) -> tuple[str | None, str | None]:
    svg = type_cell.find("svg")
    if svg is None:
        return None, None
    shape = svg.find(["circle", "path", "rect", "polygon", "ellipse"])
    fill = (shape.get("fill") if shape else None) or svg.get("fill")
    if not fill:
        return None, None
    return _DIFFICULTY_COLORS.get(fill.strip().lower()), fill.strip()


def _row_status(
    status_cell: Tag, widget_id: str | None, colors: dict[str, str]
) -> tuple[str, str, str | None]:
    text = _clean(status_cell.get_text(" ", strip=True))
    color = colors.get(widget_id) if widget_id else None
    status = _status_from_color(color)
    if status is None:
        status = _status_from_text(text)
    return status or STATUS_UNKNOWN, text, color


def _parse_facility_table(
    table: Tag, kind: str, colors: dict[str, str]
) -> Facility | None:
    rows = _table_rows(table)
    data_rows = [r for r in rows if len(r) >= 3 and _clean(r[1].get_text())]
    if not data_rows:
        return None
    cells = data_rows[-1]
    name = _clean(cells[1].get_text(" ", strip=True))
    status, status_text, color = _row_status(cells[2], _widget_id(table), colors)
    drop = _to_int(cells[3].get_text(" ", strip=True)) if len(cells) > 3 else None

    icon_title = None
    facility_type = None
    if kind == "lift":
        svg = cells[0].find("svg")
        if svg is not None and svg.find("title") is not None:
            icon_title = _clean(svg.find("title").get_text())
        facility_type = _lift_type(name, icon_title)
    else:
        facility_type, icon_title = _slope_difficulty(cells[0])

    return Facility(
        key=slugify(name),
        name=name,
        kind=kind,
        status=status,
        status_text=status_text or None,
        status_color=color,
        facility_type=facility_type,
        vertical_drop_m=drop,
        icon=icon_title,
    )


def _parse_overview(
    table: Tag, colors: dict[str, str]
) -> tuple[dict[str, str], Facility | None]:
    overview: dict[str, str] = {}
    snowpark: Facility | None = None
    widget_id = _widget_id(table)
    for idx, cells in enumerate(_table_rows(table)):
        if len(cells) < 2:
            continue
        label = _clean(cells[0].get_text(" ", strip=True))
        value = _clean(cells[1].get_text(" ", strip=True))
        if not label:
            continue
        low = label.lower()
        if (
            idx == 0
            and not _FRACTION_RE.search(value)
            and _status_from_text(value) is None
        ):
            continue  # header row ("Category" / "Status")
        if "snowpark" in low or "snow park" in low:
            status, text, color = _row_status(cells[1], widget_id, colors)
            snowpark = Facility(
                key="snowpark",
                name="Snowpark",
                kind="snowpark",
                status=status,
                status_text=text or None,
                status_color=color,
            )
            overview["snowpark"] = value
        elif any(w in low for w in ("lift", "impiant", "bergbahn", "remont")):
            overview["lifts"] = value
        elif any(w in low for w in ("slope", "piste")):
            overview["slopes"] = value
        else:
            overview[slugify(label)] = value
    return overview, snowpark


def _parse_opening_info(soup: BeautifulSoup) -> list[str]:
    heading = None
    for h in soup.find_all(re.compile(r"^h[1-6]$")):
        if re.search(
            r"opening (dates|hours)|date e orari|öffnungszeiten|horaires",
            h.get_text(" ", strip=True),
            re.IGNORECASE,
        ):
            heading = h
            break
    if heading is None:
        return []
    editor = None
    for widget in soup.select(".elementor-widget-text-editor"):
        if heading in widget.find_all_previous():
            editor = widget
            break
    if editor is None:
        return []
    lines: list[str] = []
    for el in editor.find_all(["p", "li"]):
        text = _clean(el.get_text(" ", strip=True))
        text = re.sub(r"\s+([:;,.])", r"\1", text)
        if text:
            lines.append(text)
    return lines


def parse_plant_page(
    html: str,
) -> tuple[list[Facility], list[Facility], Facility | None, dict[str, str], list[str]]:
    """Parse the lift & slope status page."""
    soup = BeautifulSoup(html, "html.parser")
    colors = _icon_colors(html)
    tables = soup.select("table.jet-table")
    if not tables:
        raise SanDomenicoParseError(
            "No status tables found on the plant situation page"
        )

    overview: dict[str, str] = {}
    snowpark: Facility | None = None
    lifts: list[Facility] = []
    slopes: list[Facility] = []
    section: str | None = None

    for table in tables:
        rows = _table_rows(table)
        header = (
            [_clean(c.get_text(" ", strip=True)).lower() for c in rows[0]]
            if rows
            else []
        )
        header_text = " ".join(header)
        if len(header) == 2 and not any(h in header_text for h in ("name", "nome")):
            ov, sp = _parse_overview(table, colors)
            overview.update(ov)
            snowpark = sp or snowpark
            continue
        if any(h in header_text for h in ("type", "tipo", "typ")):
            # A table with a filled-in header starts a new section.
            prev_heading = table.find_previous(["h1", "h2", "h3", "h4"])
            heading = (
                _clean(prev_heading.get_text(" ", strip=True)).lower()
                if prev_heading
                else ""
            )
            if re.search(r"slope|piste|pisten", heading):
                section = "slope"
            elif re.search(r"lift|impiant|bergbahn|remont", heading) or section is None:
                section = "lift"
            elif section == "lift":
                section = "slope"
        if section is None:
            continue
        facility = _parse_facility_table(table, section, colors)
        if facility is None:
            continue
        (lifts if section == "lift" else slopes).append(facility)

    if not lifts and not slopes:
        raise SanDomenicoParseError(
            "No lifts or slopes found on the plant situation page"
        )

    # Make keys unique in case of duplicate names.
    for group in (lifts, slopes):
        seen: dict[str, int] = {}
        for f in group:
            if f.key in seen:
                seen[f.key] += 1
                f.key = f"{f.key}_{seen[f.key]}"
            else:
                seen[f.key] = 1

    return lifts, slopes, snowpark, overview, _parse_opening_info(soup)


# --------------------------------------------------------------------------- weather page


def _parse_forecast(soup: BeautifulSoup) -> list[ForecastPeriod]:
    forecast: list[ForecastPeriod] = []
    for item in soup.select(".jet-listing-grid__item"):
        values = [
            _clean(v.get_text(" ", strip=True))
            for v in item.select(".jet-listing-dynamic-field__content")
        ]
        if not values:
            continue
        date_text = values[0]
        date = _parse_date(date_text)
        headings = [
            _clean(h.get_text(" ", strip=True))
            for h in item.find_all(re.compile(r"^h[1-6]$"))
        ]
        periods = [h for h in headings if h.lower() in _PERIODS]
        icons = [_mask_icon(s) for s in item.select(".sd-weather-icon")]
        # Each period contributes: temperature, wind, precipitation (in that order).
        rest = values[1:]
        chunks = [rest[i : i + 3] for i in range(0, len(rest), 3)]
        for idx, chunk in enumerate(chunks):
            if not chunk:
                continue
            if idx < len(periods):
                period = _PERIODS.get(periods[idx].lower(), periods[idx].lower())
            else:
                period = f"period_{idx + 1}"
            icon = icons[idx] if idx < len(icons) else None
            wind = next(
                (
                    c
                    for c in chunk[1:]
                    if re.search(r"wind|vento|vent", c, re.IGNORECASE)
                ),
                None,
            )
            precip = next(
                (
                    c
                    for c in chunk[1:]
                    if re.search(r"precip|niederschlag|pluie", c, re.IGNORECASE)
                ),
                None,
            )
            forecast.append(
                ForecastPeriod(
                    date=date,
                    date_text=date_text or None,
                    period=period,
                    condition=_WEATHER_ICONS.get(icon, (icon, None))[0]
                    if icon
                    else None,
                    condition_icon=icon,
                    temperature=_to_float(chunk[0]),
                    wind_kmh=_to_float(wind),
                    precipitation_mm=_to_float(precip),
                )
            )
    return forecast


def parse_weather_page(html: str) -> Weather:
    """Parse the weather & snow bulletin page."""
    soup = BeautifulSoup(html, "html.parser")
    weather = Weather()

    # Current conditions icon.
    icon = _mask_icon(soup.select_one(".sd-weather-live-icon"))
    if icon:
        weather.condition_icon = icon
        weather.condition, weather.ha_condition = _WEATHER_ICONS.get(
            icon, (icon.replace("-", " ").capitalize(), None)
        )

    for span in soup.select(".sd-weather-current-value"):
        value = _clean(span.get_text(" ", strip=True))
        context = (
            _clean(span.parent.get_text(" ", strip=True)) if span.parent else value
        )
        low = context.lower()
        if re.search(r"wind|vento|vent", low):
            if weather.wind_kmh is None:
                weather.wind_kmh = _to_float(value)
        elif re.search(r"precip|niederschlag|pluie", low):
            if weather.precipitation_mm is None:
                weather.precipitation_mm = _to_float(value)
        elif "°" in value and weather.temperature is None:
            weather.temperature = _to_float(value)

    # Snow report headlines: "San Domenico:" / "20 cm".
    for headline in soup.select(".jet-headline"):
        first = headline.select_one(".jet-headline__first")
        second = headline.select_one(".jet-headline__second")
        if first is None or second is None:
            continue
        label = _clean(first.get_text(" ", strip=True)).rstrip(":").strip().lower()
        value = _clean(second.get_text(" ", strip=True))
        key = _SNOW_LOCATIONS.get(label)
        if key and "cm" in value.lower():
            weather.snow_depth_cm[key] = _to_int(value)

    # Weather data location.
    text = soup.get_text(" ", strip=True)
    m = re.search(
        r"(?:Weather data location|Localizzazione Meteo)\s*:\s*(.{2,60}?)\s+"
        r"(?:Weather data source|Fonte)",
        text,
    )
    if m:
        weather.location = _clean(m.group(1))

    weather.forecast = _parse_forecast(soup)

    if (
        weather.temperature is None
        and weather.wind_kmh is None
        and not weather.snow_depth_cm
    ):
        raise SanDomenicoParseError("No weather data found on the weather page")
    return weather


# --------------------------------------------------------------------------- client


class SanDomenicoClient:
    """Fetch and parse the San Domenico Ski live pages."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialise with an aiohttp session (e.g. from Home Assistant)."""
        self._session = session

    async def _get(self, url: str) -> tuple[str, str | None]:
        # Cache-busting query string: the site sits behind a proxy cache that can
        # serve stale copies of the plain URL for some language versions.
        params = {"_": str(int(time.time()))}
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "en",
            "Cache-Control": "no-cache",
        }
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                resp = await self._session.get(url, params=params, headers=headers)
                async with resp:
                    if resp.status != 200:
                        raise SanDomenicoConnectionError(
                            f"HTTP {resp.status} fetching {url}"
                        )
                    return await resp.text(), resp.headers.get("Last-Modified")
        except SanDomenicoError:
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise SanDomenicoConnectionError(f"Error fetching {url}: {err}") from err

    async def async_get_data(self) -> SanDomenicoData:
        """Fetch both pages and return the combined data."""
        (plant_html, plant_lm), (weather_html, weather_lm) = await asyncio.gather(
            self._get(PLANT_URL), self._get(WEATHER_URL)
        )
        loop = asyncio.get_running_loop()
        lifts, slopes, snowpark, overview, opening = await loop.run_in_executor(
            None, parse_plant_page, plant_html
        )
        try:
            weather = await loop.run_in_executor(None, parse_weather_page, weather_html)
        except SanDomenicoParseError as err:
            _LOGGER.warning("Could not parse weather page: %s", err)
            weather = Weather()
        return SanDomenicoData(
            lifts=lifts,
            slopes=slopes,
            snowpark=snowpark,
            overview=overview,
            opening_info=opening,
            weather=weather,
            fetched_at=datetime.now(UTC),
            plant_last_modified=plant_lm,
            weather_last_modified=weather_lm,
        )
