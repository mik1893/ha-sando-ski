"""Constants for the San Domenico Ski integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "san_domenico_ski"
NAME = "San Domenico Ski"
MANUFACTURER = "San Domenico Ski S.r.l."

BASE_URL = "https://www.san-domenico.com"
PLANT_PATH = "/en/winter/info-live/plant-situation/"
WEATHER_PATH = "/en/winter/info-live/weather/"
PLANT_URL = BASE_URL + PLANT_PATH
WEATHER_URL = BASE_URL + WEATHER_PATH

CONF_SCAN_INTERVAL = "scan_interval"
DEFAULT_SCAN_INTERVAL = 15  # minutes
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 180
DEFAULT_UPDATE_INTERVAL = timedelta(minutes=DEFAULT_SCAN_INTERVAL)

REQUEST_TIMEOUT = 30  # seconds

DEVICE_LIFTS = "lifts"
DEVICE_SLOPES = "slopes"
DEVICE_WEATHER = "weather"

ATTRIBUTION = "Data provided by San Domenico Ski (san-domenico.com)"
