"""Home Assistant integration tests (config flow, setup, entities)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from conftest import load

from custom_components.san_domenico_ski.api import (
    SanDomenicoConnectionError,
    SanDomenicoData,
    parse_plant_page,
    parse_weather_page,
)
from custom_components.san_domenico_ski.const import DOMAIN

CLIENT = (
    "custom_components.san_domenico_ski.coordinator.SanDomenicoClient.async_get_data"
)
FLOW_CLIENT = (
    "custom_components.san_domenico_ski.config_flow.SanDomenicoClient.async_get_data"
)


def fixture_data(
    plant: str = "plant_en.html", weather: str | None = "weather_en.html"
) -> SanDomenicoData:
    from datetime import datetime, timezone

    lifts, slopes, snowpark, overview, opening = parse_plant_page(load(plant))
    w = parse_weather_page(load(weather)) if weather else None
    data = SanDomenicoData(
        lifts=lifts,
        slopes=slopes,
        snowpark=snowpark,
        overview=overview,
        opening_info=opening,
        fetched_at=datetime.now(timezone.utc),
    )
    if w is not None:
        data.weather = w
    return data


async def setup_entry(
    hass: HomeAssistant, data: SanDomenicoData | None = None
) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="San Domenico Ski",
        data={"scan_interval": 15},
        unique_id=DOMAIN,
    )
    entry.add_to_hass(hass)
    with patch(CLIENT, AsyncMock(return_value=data or fixture_data())):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def state_by_unique(
    hass: HomeAssistant, entry: MockConfigEntry, platform: str, suffix: str
):
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        platform, DOMAIN, f"{entry.entry_id}_{suffix}"
    )
    assert entity_id is not None, f"missing {platform} {suffix}"
    return hass.states.get(entity_id)


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch(FLOW_CLIENT, AsyncMock(return_value=fixture_data())):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"scan_interval": 10}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "San Domenico Ski"
    assert result["data"] == {"scan_interval": 10}
    await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_config_flow_cannot_connect(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    with patch(FLOW_CLIENT, AsyncMock(side_effect=SanDomenicoConnectionError("boom"))):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    with patch(FLOW_CLIENT, AsyncMock(return_value=fixture_data())):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"scan_interval": 15}
    await hass.config_entries.async_unload(result["result"].entry_id)
    await hass.async_block_till_done()


async def test_single_instance(hass: HomeAssistant) -> None:
    MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_setup_entities(hass: HomeAssistant) -> None:
    entry = await setup_entry(hass)
    assert entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    binary = [e for e in entries if e.domain == "binary_sensor"]
    sensors = [e for e in entries if e.domain == "sensor"]
    assert len(binary) == 6 + 18 + 1
    assert len(sensors) == 15

    lift = state_by_unique(hass, entry, "binary_sensor", "lift_cf4_ciamporino")
    assert lift.state == STATE_ON
    assert lift.attributes["lift_type"] == "chairlift"
    assert lift.attributes["vertical_drop_m"] == 222
    assert lift.attributes["device_class"] == "opening"

    slope = state_by_unique(hass, entry, "binary_sensor", "slope_diei_1")
    assert slope.state == STATE_OFF
    assert slope.attributes["difficulty"] == "black"
    assert slope.attributes["status"] == "closed"

    snowpark = state_by_unique(hass, entry, "binary_sensor", "snowpark_snowpark")
    assert snowpark.state == STATE_OFF

    assert state_by_unique(hass, entry, "sensor", "lifts_open").state == "6"
    slopes_open = state_by_unique(hass, entry, "sensor", "slopes_open")
    assert slopes_open.state == "11"
    assert slopes_open.attributes["site_summary"] == "12/18 Open"
    assert "Diei 1" in slopes_open.attributes["closed"]
    assert state_by_unique(hass, entry, "sensor", "temperature").state == "-5.9"
    assert state_by_unique(hass, entry, "sensor", "wind_speed").state == "8.6"
    assert state_by_unique(hass, entry, "sensor", "snow_depth_dosso").state == "80"
    cond = state_by_unique(hass, entry, "sensor", "weather_condition")
    assert cond.state == "Clear"
    forecast = state_by_unique(hass, entry, "sensor", "forecast")
    assert len(forecast.attributes["forecast"]) == 9

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert sorted(d.name for d in devices) == [
        "San Domenico Ski - Lifts",
        "San Domenico Ski - Slopes",
        "San Domenico Ski - Weather",
    ]

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_update_changes_and_new_facility(hass: HomeAssistant) -> None:
    entry = await setup_entry(hass)
    coordinator = entry.runtime_data

    data = fixture_data()
    slope = next(s for s in data.slopes if s.key == "diei_1")
    slope.status = "open"
    from custom_components.san_domenico_ski.api import Facility

    data.slopes.append(
        Facility(
            key="new_slope",
            name="New Slope",
            kind="slope",
            status="open",
            facility_type="blue",
        )
    )
    with patch(CLIENT, AsyncMock(return_value=data)):
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    assert (
        state_by_unique(hass, entry, "binary_sensor", "slope_diei_1").state == STATE_ON
    )
    assert (
        state_by_unique(hass, entry, "binary_sensor", "slope_new_slope").state
        == STATE_ON
    )
    assert state_by_unique(hass, entry, "sensor", "slopes_open").state == "13"


async def test_unknown_status_is_unavailable(hass: HomeAssistant) -> None:
    data = fixture_data()
    data.lifts[0].status = "unknown"
    entry = await setup_entry(hass, data)
    st = state_by_unique(
        hass, entry, "binary_sensor", "lift_gbk8_san_domenico_alpe_ciamporino"
    )
    assert st.state not in (STATE_ON, STATE_OFF)


async def test_missing_weather_values(hass: HomeAssistant) -> None:
    entry = await setup_entry(hass, fixture_data(weather=None))
    assert (
        state_by_unique(hass, entry, "sensor", "temperature").state == STATE_UNAVAILABLE
    )
    assert state_by_unique(hass, entry, "sensor", "lifts_open").state == "6"


async def test_connection_error_sets_retry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    with patch(CLIENT, AsyncMock(side_effect=SanDomenicoConnectionError("down"))):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_options_flow(hass: HomeAssistant) -> None:
    entry = await setup_entry(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    with patch(CLIENT, AsyncMock(return_value=fixture_data())):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"scan_interval": 30}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"scan_interval": 30}
    assert entry.runtime_data.update_interval.total_seconds() == 30 * 60
