"""Unit tests for the HTML parsers."""

from __future__ import annotations

import re

import pytest

from conftest import load

from custom_components.san_domenico_ski.api import (
    SanDomenicoParseError,
    parse_plant_page,
    parse_weather_page,
    slugify,
)


def by_name(items):
    return {f.name: f for f in items}


def test_plant_en_lifts():
    lifts, slopes, snowpark, overview, opening = parse_plant_page(load("plant_en.html"))
    assert len(lifts) == 6
    names = [l.name for l in lifts]
    assert names == [
        "GBK8 San Domenico – Alpe Ciamporino",
        "CF4 Ciamporino",
        "CD4 Ciamporino – Dosso",
        "SBK6 Bondolero",
        "Magic Carpet 1",
        "Magic Carpet 2",
    ]
    assert all(l.status == "open" for l in lifts)
    types = [l.facility_type for l in lifts]
    assert types == [
        "gondola",
        "chairlift",
        "chairlift",
        "chairlift",
        "magic carpet",
        "magic carpet",
    ]
    assert lifts[0].vertical_drop_m == 616
    assert lifts[4].vertical_drop_m == 14
    assert overview["lifts"] == "6/6 Open"


def test_plant_en_slopes():
    lifts, slopes, snowpark, overview, opening = parse_plant_page(load("plant_en.html"))
    assert len(slopes) == 18
    s = by_name(slopes)
    assert s["Diei 1"].status == "closed"
    assert s["Diei 1"].facility_type == "black"
    assert s["Diei 2"].status == "open"
    assert s["Diei 2"].facility_type == "red"
    assert s["Beginner Ski Area"].facility_type == "blue"
    assert s["The Dosso"].vertical_drop_m == 589
    assert (
        sum(1 for x in slopes if x.is_open) == 11
    )  # the site overview text says 12/18, which does not match its own rows
    assert overview["slopes"] == "12/18 Open"
    assert len({x.key for x in slopes}) == 18


def test_snowpark_and_opening_info():
    _, _, snowpark, overview, opening = parse_plant_page(load("plant_en.html"))
    assert snowpark is not None
    assert snowpark.status == "closed"
    assert snowpark.is_open is False
    assert any("8:30" in line for line in opening)
    assert any("Season opens" in line for line in opening)


def test_italian_page_status_words():
    lifts, slopes, snowpark, overview, _ = parse_plant_page(load("plant_it.html"))
    assert len(lifts) == 6 and len(slopes) == 18
    assert by_name(slopes)["Diei 3"].status == "closed"
    assert by_name(slopes)["Diei 3"].status_text == "Chiuso"
    assert snowpark.status == "closed"


def test_french_page_wrong_text_but_colour_wins():
    """The French page labels closed slopes 'Ouvert'; the dot colour is authoritative."""
    lifts, slopes, snowpark, overview, _ = parse_plant_page(load("plant_fr.html"))
    s = by_name(slopes)
    assert s["Diei 1"].status_text == "Ouvert"
    assert s["Diei 1"].status == "closed"
    assert (
        sum(1 for x in slopes if x.is_open) == 11
    )  # the site overview text says 12/18, which does not match its own rows
    assert snowpark.status == "closed"


def _set_color(html: str, widget_id: str, color: str) -> str:
    return re.sub(
        r"(\.elementor-element-"
        + widget_id
        + r" \.jet-table__body-cell \.jet-table__cell-icon\{color:)#[0-9A-Fa-f]+",
        r"\g<1>" + color,
        html,
    )


def test_status_change_is_followed():
    html = load("plant_en.html")
    # Diei 1 widget edf7c78 is closed (red). Make it green.
    changed = _set_color(html, "edf7c78", "#52C032")
    _, slopes, _, _, _ = parse_plant_page(changed)
    assert by_name(slopes)["Diei 1"].status == "open"


def test_text_fallback_when_colour_missing():
    html = load("plant_en.html")
    # Remove all status dot colour rules -> fall back to the status text.
    stripped = re.sub(
        r"\.jet-table__cell-icon\{color:#[0-9A-Fa-f]+;?\}",
        ".jet-table__cell-icon{}",
        html,
    )
    _, slopes, snowpark, _, _ = parse_plant_page(stripped)
    s = by_name(slopes)
    assert s["Diei 1"].status == "closed"
    assert s["Diei 2"].status == "open"
    assert snowpark.status == "closed"


def test_unknown_and_scheduled_status():
    html = load("plant_en.html")
    stripped = re.sub(
        r"\.jet-table__cell-icon\{color:#[0-9A-Fa-f]+;?\}",
        ".jet-table__cell-icon{}",
        html,
    )
    # Replace the status text of Diei 2 (open) with a scheduled note.
    i = stripped.find(">Diei 2<")
    j = stripped.find(">Open<", i)
    scheduled = stripped[:j] + ">Scheduled 10:00<" + stripped[j + len(">Open<") :]
    _, slopes, _, _, _ = parse_plant_page(scheduled)
    d2 = by_name(slopes)["Diei 2"]
    assert d2.status == "unknown"
    assert d2.is_open is None
    assert d2.status_text == "Scheduled 10:00"


def test_missing_vertical_drop():
    html = load("plant_en.html")
    html = html.replace(">616 m<", "><", 1)
    lifts, _, _, _, _ = parse_plant_page(html)
    assert lifts[0].vertical_drop_m is None
    assert lifts[0].status == "open"


def test_unrecognised_page_raises():
    with pytest.raises(SanDomenicoParseError):
        parse_plant_page("<html><body><p>Maintenance</p></body></html>")
    with pytest.raises(SanDomenicoParseError):
        parse_weather_page("<html><body><p>Maintenance</p></body></html>")


def test_weather_page():
    w = parse_weather_page(load("weather_en.html"))
    assert w.temperature == -5.9
    assert w.wind_kmh == 8.6
    assert w.precipitation_mm == 0.0
    assert w.condition == "Clear"
    assert w.ha_condition == "sunny"
    assert w.location == "Alpe Ciamporino"
    assert w.snow_depth_cm == {"san_domenico": 20, "ciamporino": 40, "dosso": 80}
    assert len(w.forecast) == 9
    f0 = w.forecast[0]
    assert (
        f0.date,
        f0.period,
        f0.condition,
        f0.temperature,
        f0.wind_kmh,
        f0.precipitation_mm,
    ) == (
        "2026-12-28",
        "morning",
        "Snow",
        -2.7,
        10.1,
        0.1,
    )
    assert [f.period for f in w.forecast[:3]] == ["morning", "afternoon", "evening"]


def test_weather_missing_values():
    html = load("weather_en.html")
    # Blank only the wind value.
    html = html.replace(">8.6 Km/h<", "><", 1)
    w = parse_weather_page(html)
    assert w.wind_kmh is None
    assert w.temperature == -5.9


def test_weather_all_missing_raises():
    html = load("weather_en.html")
    html = re.sub(
        r'(<span class="sd-weather-current-value">)[^<]*(</span>)', r"\1-\2", html
    )
    html = re.sub(
        r'(jet-headline__second"><span class="jet-headline__label">)\d+ cm', r"\1", html
    )
    with pytest.raises(SanDomenicoParseError):
        parse_weather_page(html)


def test_weather_comma_decimals():
    html = load("weather_en.html").replace(">-5.9°<", ">-5,9°<")
    assert parse_weather_page(html).temperature == -5.9


def test_slugify():
    assert (
        slugify("GBK8 San Domenico – Alpe Ciamporino")
        == "gbk8_san_domenico_alpe_ciamporino"
    )
    assert slugify("Diei - Variant 1") == "diei_variant_1"
