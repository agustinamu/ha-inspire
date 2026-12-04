from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

SERVICE = "inspire_inspire_send"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations, hass):
    hass.config.components.add("esphome")  # dependency, without loading the real integration
    yield


@pytest.fixture(autouse=True)
def short_pairing_wait():
    with patch("custom_components.inspire.config_flow.PAIRING_TIMEOUT_S", 0.05):
        yield


@pytest.fixture
def sent(hass):
    """The bridge: a mocked esphome.inspire_inspire_send action. Returns its calls."""
    return async_mock_service(hass, "esphome", SERVICE)
