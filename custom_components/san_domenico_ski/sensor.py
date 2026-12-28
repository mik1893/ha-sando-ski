"""Sensors: lift/slope summaries and weather & snow data."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    UnitOfLength,
    UnitOfPrecipitationDepth,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from .api import Facility, SanDomenicoData
from .const import DEVICE_LIFTS, DEVICE_SLOPES, DEVICE_WEATHER
from .coordinator import SanDomenicoConfigEntry
from .entity import SanDomenicoEntity

PARALLEL_UPDATES = 0


def _count(items: list[Facility], open_: bool | None = None) -> int:
    if open_ is None:
        return len(items)
    return sum(1 for f in items if f.is_open is open_)


def _pct(items: list[Facility]) -> float | None:
    if not items:
        return None
    return round(100 * _count(items, True) / len(items), 1)


def _names(items: list[Facility], open_: bool) -> list[str]:
    return [f.name for f in items if f.is_open is open_]


def _snow(key: str) -> Callable[[SanDomenicoData], StateType]:
    return lambda d: d.weather.snow_depth_cm.get(key)


@dataclass(frozen=True, kw_only=True)
class SanDomenicoSensorDescription(SensorEntityDescription):
    """Sensor description with value and attribute callbacks."""

    device: str
    value_fn: Callable[[SanDomenicoData], StateType | datetime]
    attrs_fn: Callable[[SanDomenicoData], dict[str, Any]] | None = None


def _lift_attrs(d: SanDomenicoData) -> dict[str, Any]:
    return {
        "site_summary": d.overview.get("lifts"),
        "open": _names(d.lifts, True),
        "closed": _names(d.lifts, False),
        "unknown": [f.name for f in d.lifts if f.is_open is None],
    }


def _slope_attrs(d: SanDomenicoData) -> dict[str, Any]:
    by_difficulty: dict[str, dict[str, int]] = {}
    for s in d.slopes:
        diff = s.facility_type or "unknown"
        bucket = by_difficulty.setdefault(diff, {"open": 0, "total": 0})
        bucket["total"] += 1
        if s.is_open:
            bucket["open"] += 1
    return {
        "site_summary": d.overview.get("slopes"),
        "open": _names(d.slopes, True),
        "closed": _names(d.slopes, False),
        "unknown": [f.name for f in d.slopes if f.is_open is None],
        "by_difficulty": by_difficulty,
    }


def _weather_attrs(d: SanDomenicoData) -> dict[str, Any]:
    return {
        "location": d.weather.location,
        "icon": d.weather.condition_icon,
        "ha_condition": d.weather.ha_condition,
    }


def _forecast_attrs(d: SanDomenicoData) -> dict[str, Any]:
    return {"forecast": [p.as_dict() for p in d.weather.forecast]}


def _last_update_attrs(d: SanDomenicoData) -> dict[str, Any]:
    return {
        "plant_page_last_modified": d.plant_last_modified,
        "weather_page_last_modified": d.weather_last_modified,
        "opening_info": d.opening_info,
    }


SENSORS: tuple[SanDomenicoSensorDescription, ...] = (
    # ---- Lifts
    SanDomenicoSensorDescription(
        key="lifts_open",
        translation_key="lifts_open",
        device=DEVICE_LIFTS,
        icon="mdi:gondola",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: _count(d.lifts, True),
        attrs_fn=_lift_attrs,
    ),
    SanDomenicoSensorDescription(
        key="lifts_total",
        translation_key="lifts_total",
        device=DEVICE_LIFTS,
        icon="mdi:gondola",
        entity_registry_enabled_default=False,
        value_fn=lambda d: _count(d.lifts),
    ),
    SanDomenicoSensorDescription(
        key="lifts_open_percentage",
        translation_key="lifts_open_percentage",
        device=DEVICE_LIFTS,
        icon="mdi:percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: _pct(d.lifts),
    ),
    # ---- Slopes
    SanDomenicoSensorDescription(
        key="slopes_open",
        translation_key="slopes_open",
        device=DEVICE_SLOPES,
        icon="mdi:ski",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: _count(d.slopes, True),
        attrs_fn=_slope_attrs,
    ),
    SanDomenicoSensorDescription(
        key="slopes_total",
        translation_key="slopes_total",
        device=DEVICE_SLOPES,
        icon="mdi:ski",
        entity_registry_enabled_default=False,
        value_fn=lambda d: _count(d.slopes),
    ),
    SanDomenicoSensorDescription(
        key="slopes_open_percentage",
        translation_key="slopes_open_percentage",
        device=DEVICE_SLOPES,
        icon="mdi:percent",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=0,
        value_fn=lambda d: _pct(d.slopes),
    ),
    # ---- Weather
    SanDomenicoSensorDescription(
        key="temperature",
        translation_key="temperature",
        device=DEVICE_WEATHER,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.weather.temperature,
    ),
    SanDomenicoSensorDescription(
        key="wind_speed",
        translation_key="wind_speed",
        device=DEVICE_WEATHER,
        device_class=SensorDeviceClass.WIND_SPEED,
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.weather.wind_kmh,
    ),
    SanDomenicoSensorDescription(
        key="precipitation",
        translation_key="precipitation",
        device=DEVICE_WEATHER,
        device_class=SensorDeviceClass.PRECIPITATION,
        native_unit_of_measurement=UnitOfPrecipitationDepth.MILLIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.weather.precipitation_mm,
    ),
    SanDomenicoSensorDescription(
        key="weather_condition",
        translation_key="weather_condition",
        device=DEVICE_WEATHER,
        icon="mdi:weather-partly-cloudy",
        value_fn=lambda d: d.weather.condition,
        attrs_fn=_weather_attrs,
    ),
    SanDomenicoSensorDescription(
        key="snow_depth_san_domenico",
        translation_key="snow_depth_san_domenico",
        device=DEVICE_WEATHER,
        icon="mdi:snowflake",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.CENTIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_snow("san_domenico"),
    ),
    SanDomenicoSensorDescription(
        key="snow_depth_ciamporino",
        translation_key="snow_depth_ciamporino",
        device=DEVICE_WEATHER,
        icon="mdi:snowflake",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.CENTIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_snow("ciamporino"),
    ),
    SanDomenicoSensorDescription(
        key="snow_depth_dosso",
        translation_key="snow_depth_dosso",
        device=DEVICE_WEATHER,
        icon="mdi:snowflake",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.CENTIMETERS,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_snow("dosso"),
    ),
    SanDomenicoSensorDescription(
        key="forecast",
        translation_key="forecast",
        device=DEVICE_WEATHER,
        icon="mdi:weather-cloudy-clock",
        value_fn=lambda d: (
            d.weather.forecast[0].condition if d.weather.forecast else None
        ),
        attrs_fn=_forecast_attrs,
    ),
    SanDomenicoSensorDescription(
        key="last_update",
        translation_key="last_update",
        device=DEVICE_WEATHER,
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.fetched_at,
        attrs_fn=_last_update_attrs,
    ),
)


class SanDomenicoSensor(SanDomenicoEntity, SensorEntity):
    """A summary / weather sensor."""

    entity_description: SanDomenicoSensorDescription

    def __init__(
        self,
        coordinator,
        entry: SanDomenicoConfigEntry,
        description: SanDomenicoSensorDescription,
    ) -> None:
        """Initialise."""
        super().__init__(coordinator, entry, description.device, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType | datetime:
        """Return the sensor value."""
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def available(self) -> bool:
        """Unavailable when the value is missing."""
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Extra attributes."""
        if self.coordinator.data is None or self.entity_description.attrs_fn is None:
            return None
        return self.entity_description.attrs_fn(self.coordinator.data)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SanDomenicoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(SanDomenicoSensor(coordinator, entry, desc) for desc in SENSORS)
