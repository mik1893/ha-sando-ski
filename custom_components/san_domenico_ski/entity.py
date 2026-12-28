"""Base entities and device helpers for San Domenico Ski."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTRIBUTION,
    DEVICE_LIFTS,
    DEVICE_SLOPES,
    DEVICE_WEATHER,
    DOMAIN,
    MANUFACTURER,
    PLANT_URL,
    WEATHER_URL,
)
from .coordinator import SanDomenicoConfigEntry, SanDomenicoCoordinator

_DEVICE_NAMES = {
    DEVICE_LIFTS: "San Domenico Ski - Lifts",
    DEVICE_SLOPES: "San Domenico Ski - Slopes",
    DEVICE_WEATHER: "San Domenico Ski - Weather",
}
_DEVICE_MODELS = {
    DEVICE_LIFTS: "Lift status",
    DEVICE_SLOPES: "Slope status",
    DEVICE_WEATHER: "Weather & snow bulletin",
}


def device_info(entry_id: str, device: str) -> DeviceInfo:
    """Return the DeviceInfo for one of the three sub-devices."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{device}")},
        name=_DEVICE_NAMES[device],
        manufacturer=MANUFACTURER,
        model=_DEVICE_MODELS[device],
        entry_type=DeviceEntryType.SERVICE,
        configuration_url=WEATHER_URL if device == DEVICE_WEATHER else PLANT_URL,
    )


class SanDomenicoEntity(CoordinatorEntity[SanDomenicoCoordinator]):
    """Base class for San Domenico Ski entities."""

    _attr_has_entity_name = True
    _attr_attribution = ATTRIBUTION

    def __init__(
        self,
        coordinator: SanDomenicoCoordinator,
        entry: SanDomenicoConfigEntry,
        device: str,
        unique_suffix: str,
    ) -> None:
        """Initialise the entity."""
        super().__init__(coordinator)
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{unique_suffix}"
        self._attr_device_info = device_info(entry.entry_id, device)


def async_add_dynamic_entities(
    entry: SanDomenicoConfigEntry,
    coordinator: SanDomenicoCoordinator,
    async_add_entities: AddEntitiesCallback,
    discover: Callable[[], Iterable[Entity]],
) -> None:
    """Add entities now and whenever new ones appear in later updates.

    ``discover`` returns all entities that should exist for the current data;
    entities whose unique_id was already added are skipped.
    """
    known: set[str] = set()

    @callback
    def _check() -> None:
        new = []
        for entity in discover():
            uid = entity.unique_id
            if uid is None or uid in known:
                continue
            known.add(uid)
            new.append(entity)
        if new:
            async_add_entities(new)

    _check()
    entry.async_on_unload(coordinator.async_add_listener(_check))
