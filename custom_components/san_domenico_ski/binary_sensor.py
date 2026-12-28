"""Binary sensors: one open/closed sensor per lift, per slope, and the snowpark."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .api import Facility
from .const import DEVICE_LIFTS, DEVICE_SLOPES
from .coordinator import SanDomenicoConfigEntry
from .entity import SanDomenicoEntity, async_add_dynamic_entities

PARALLEL_UPDATES = 0

_LIFT_ICONS = {
    "gondola": ("mdi:gondola", "mdi:gondola"),
    "chairlift": ("mdi:chair-lift", "mdi:chair-lift"),
    "magic carpet": ("mdi:escalator-up", "mdi:escalator-up"),
}


class FacilityBinarySensor(SanDomenicoEntity, BinarySensorEntity):
    """Open (on) / closed (off) status of a lift, slope or the snowpark."""

    _attr_device_class = BinarySensorDeviceClass.OPENING

    def __init__(
        self,
        coordinator,
        entry: SanDomenicoConfigEntry,
        kind: str,
        key: str,
        name: str,
    ) -> None:
        """Initialise."""
        device = DEVICE_LIFTS if kind == "lift" else DEVICE_SLOPES
        super().__init__(coordinator, entry, device, f"{kind}_{key}")
        self._kind = kind
        self._key = key
        self._attr_name = name

    @property
    def _facility(self) -> Facility | None:
        if self.coordinator.data is None:
            return None
        return self.coordinator.data.facility(self._kind, self._key)

    @property
    def available(self) -> bool:
        """Unavailable if the facility disappeared from the page."""
        return super().available and self._facility is not None

    @property
    def is_on(self) -> bool | None:
        """True when open, False when closed, None when unknown."""
        facility = self._facility
        return None if facility is None else facility.is_open

    @property
    def icon(self) -> str | None:
        """Icon depending on facility kind and type."""
        facility = self._facility
        is_open = facility.is_open if facility else None
        if self._kind == "lift":
            return _LIFT_ICONS.get(
                (facility.facility_type if facility else None) or "", ("mdi:gondola",)
            )[0]
        if self._kind == "snowpark":
            return "mdi:snowboard"
        if is_open is False:
            return "mdi:ski-cross-country"
        return "mdi:ski"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Extra details from the status table."""
        facility = self._facility
        if facility is None:
            return None
        attrs: dict[str, Any] = {
            "status": facility.status,
            "status_text": facility.status_text,
        }
        if self._kind == "lift":
            attrs["lift_type"] = facility.facility_type
        elif self._kind == "slope":
            attrs["difficulty"] = facility.facility_type
        if facility.vertical_drop_m is not None:
            attrs["vertical_drop_m"] = facility.vertical_drop_m
        return attrs


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SanDomenicoConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the binary sensors."""
    coordinator = entry.runtime_data

    def discover():
        data = coordinator.data
        entities: list[FacilityBinarySensor] = []
        if data is None:
            return entities
        for lift in data.lifts:
            entities.append(
                FacilityBinarySensor(coordinator, entry, "lift", lift.key, lift.name)
            )
        for slope in data.slopes:
            entities.append(
                FacilityBinarySensor(coordinator, entry, "slope", slope.key, slope.name)
            )
        if data.snowpark is not None:
            entities.append(
                FacilityBinarySensor(
                    coordinator, entry, "snowpark", "snowpark", "Snowpark"
                )
            )
        return entities

    async_add_dynamic_entities(entry, coordinator, async_add_entities, discover)
