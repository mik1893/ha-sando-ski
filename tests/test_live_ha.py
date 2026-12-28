"""End-to-end test inside Home Assistant against the real website (needs internet).

Run with: pytest -q tests/test_live_ha.py --live
Skipped unless --live is given.
"""

from __future__ import annotations

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.san_domenico_ski.const import DOMAIN


@pytest.mark.enable_socket
async def test_live_setup_via_config_flow(
    hass: HomeAssistant, request, socket_enabled
) -> None:
    if not request.config.getoption("--live"):
        pytest.skip("live test; pass --live")
    import pytest_socket

    pytest_socket._remove_restrictions()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"scan_interval": 15}
    )
    await hass.async_block_till_done()
    print("FLOW", result.get("errors"), result.get("type"))
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED

    registry = er.async_get(hass)
    rows = []
    for e in sorted(
        er.async_entries_for_config_entry(registry, entry.entry_id),
        key=lambda e: e.entity_id,
    ):
        st = hass.states.get(e.entity_id)
        unit = st.attributes.get("unit_of_measurement", "") if st else ""
        rows.append(f"{e.entity_id:<70} {st.state if st else None} {unit}")
    print("\n".join(rows))
    print(f"TOTAL {len(rows)}")

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


# The live HTTPS connection leaves an SSL shutdown timer behind briefly; allow it.
pytestmark = pytest.mark.parametrize("expected_lingering_timers", [True])
