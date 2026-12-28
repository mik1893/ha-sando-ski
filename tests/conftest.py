"""Shared fixtures."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    # pytest-homeassistant-custom-component ships a regular ``custom_components``
    # package in its testing_config, which shadows the repository one. Link our
    # integration into it so Home Assistant can discover it during tests.
    import pytest_homeassistant_custom_component as _phcc

    _target = (
        Path(_phcc.__file__).parent
        / "testing_config"
        / "custom_components"
        / "san_domenico_ski"
    )
    _source = ROOT / "custom_components" / "san_domenico_ski"
    if _target.is_symlink() and Path(os.readlink(_target)) != _source:
        _target.unlink()
    if not _target.exists():
        _target.symlink_to(_source, target_is_directory=True)
except ImportError:  # pragma: no cover
    pass

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


try:
    import pytest_homeassistant_custom_component  # noqa: F401

    pytest_plugins = "pytest_homeassistant_custom_component"
except ImportError:  # pragma: no cover
    pass


try:
    from homeassistant.core import HomeAssistant  # noqa: F401

    @pytest.fixture(autouse=True)
    def auto_enable_custom_integrations(request):
        """Enable loading custom integrations in all tests."""
        if "hass" in request.fixturenames:
            request.getfixturevalue("enable_custom_integrations")
        yield
except ImportError:  # pragma: no cover
    pass

try:
    import pycares

    @pytest.fixture(scope="session", autouse=True)
    def _start_pycares_shutdown_thread():
        """Start pycares' daemon shutdown thread before per-test thread checks.

        aiohttp's async DNS resolver lazily starts this daemon thread on first
        use; without this, the first test that creates a client session fails
        the lingering-thread check at teardown.
        """
        try:
            pycares.Channel()
        except Exception:  # pragma: no cover
            pass
        yield
except ImportError:  # pragma: no cover
    pass


def pytest_addoption(parser):
    parser.addoption(
        "--live", action="store_true", default=False, help="run live network tests"
    )
