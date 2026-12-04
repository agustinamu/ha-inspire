from unittest.mock import patch

import pytest
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

ACTION = "inspire_inspire_send"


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
    """The bridge's action, esphome.inspire_inspire_send (mocked). Returns its calls."""
    return async_mock_service(hass, "esphome", ACTION)


@pytest.fixture
def bridge_device(hass, sent) -> str:
    """An ESPHome device named "Lamps bridge" (node "inspire") with the bridge action. Returns its ID."""
    esphome = MockConfigEntry(domain="esphome", title="Lamps bridge", data={"device_name": "inspire"})
    esphome.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=esphome.entry_id,
        connections={(dr.CONNECTION_NETWORK_MAC, "aa:bb:cc:dd:ee:ff")},
        name="Lamps bridge",
    )
    return device.id
