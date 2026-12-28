"""Fetch live data with the integration's async client and print a summary."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent))

from custom_components.san_domenico_ski.api import SanDomenicoClient  # noqa: E402


async def main() -> None:
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(resolver=aiohttp.ThreadedResolver())
    ) as session:
        data = await SanDomenicoClient(session).async_get_data()

    print(f"Fetched at (UTC): {data.fetched_at:%Y-%m-%d %H:%M:%S}")
    print(f"Overview (site text): {data.overview}")
    print(
        f"\nLIFTS ({len(data.lifts)}), open={sum(l.is_open is True for l in data.lifts)}"
    )
    for l in data.lifts:
        print(
            f"  {l.name:<38} {l.status:<7} type={l.facility_type:<12} drop={l.vertical_drop_m} m"
        )
    print(
        f"\nSLOPES ({len(data.slopes)}), open={sum(s.is_open is True for s in data.slopes)}"
    )
    for s in data.slopes:
        print(
            f"  {s.name:<38} {s.status:<7} difficulty={s.facility_type:<6} drop={s.vertical_drop_m} m"
        )
    sp = data.snowpark
    print(
        f"\nSNOWPARK: {sp.status if sp else None} (text: {sp.status_text if sp else None})"
    )
    w = data.weather
    print("\nWEATHER")
    print(
        f"  location={w.location} condition={w.condition} ({w.condition_icon}) temp={w.temperature} °C "
        f"wind={w.wind_kmh} km/h precipitation={w.precipitation_mm} mm"
    )
    print(f"  snow depth cm: {w.snow_depth_cm}")
    print(f"  forecast periods: {len(w.forecast)}")
    for p in w.forecast:
        print(
            f"    {p.date} {p.period:<9} {str(p.condition):<14} {p.temperature} °C  wind {p.wind_kmh} km/h  precip {p.precipitation_mm} mm"
        )
    print(f"\nOpening info: {data.opening_info}")


asyncio.run(main())
