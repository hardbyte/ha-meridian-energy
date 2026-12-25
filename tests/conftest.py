"""Shared fixtures for the Meridian Energy integration tests."""

import pytest

pytest_plugins = "pytest_homeassistant_custom_component"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """Load the integration from this repository, with its recorder dependency."""
    yield
