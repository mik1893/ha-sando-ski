"""Data update coordinator for San Domenico Ski."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    SanDomenicoClient,
    SanDomenicoConnectionError,
    SanDomenicoData,
    SanDomenicoParseError,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type SanDomenicoConfigEntry = ConfigEntry["SanDomenicoCoordinator"]


def scan_interval_minutes(entry: ConfigEntry) -> int:
    """Return the configured scan interval in minutes (options override data)."""
    value = entry.options.get(
        CONF_SCAN_INTERVAL, entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    )
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        minutes = DEFAULT_SCAN_INTERVAL
    return max(MIN_SCAN_INTERVAL, min(MAX_SCAN_INTERVAL, minutes))


class SanDomenicoCoordinator(DataUpdateCoordinator[SanDomenicoData]):
    """Poll the San Domenico Ski website."""

    config_entry: SanDomenicoConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SanDomenicoConfigEntry,
        client: SanDomenicoClient,
    ) -> None:
        """Initialise the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=scan_interval_minutes(entry)),
        )
        self.client = client

    async def _async_update_data(self) -> SanDomenicoData:
        try:
            return await self.client.async_get_data()
        except SanDomenicoConnectionError as err:
            raise UpdateFailed(f"Cannot reach san-domenico.com: {err}") from err
        except SanDomenicoParseError as err:
            raise UpdateFailed(
                f"Unexpected page format on san-domenico.com: {err}"
            ) from err
