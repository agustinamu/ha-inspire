"""Restart, removal, sub-devices and a bridge that goes away while pairing."""

import asyncio

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import mock_restore_cache_with_extra_data

from custom_components.inspire import logic as L
from custom_components.inspire.const import DOMAIN

from .test_integration import add_lamp, bridge, office


async def test_restart_restores_an_off_lamp_as_uncertain(hass: HomeAssistant, bridge_device):
    mock_restore_cache_with_extra_data(hass, [(State("light.office", "off"), {"brightness": 3, "color": 2})])
    entry = await office(hass, bridge_device)
    s = entry.runtime_data.lamps["A5 5A"].state
    assert (s.on, s.brightness, s.color) == (False, 3, 2)
    assert s.on_uncertain and s.brightness_uncertain and s.color_uncertain
    assert hass.states.get("light.office").state == "off"


async def test_removing_lamps_and_bridge_clears_their_state(hass: HomeAssistant, bridge_device):
    entry = await office(hass, bridge_device)
    assert hass.config_entries.async_remove_subentry(entry, next(iter(entry.subentries)))
    await hass.async_block_till_done()
    assert not hass.data[DOMAIN]
    await add_lamp(hass, entry, "Living room", remote="C3 3C")
    assert hass.data[DOMAIN]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert not hass.data[DOMAIN]
    hass.bus.async_fire("esphome.inspire_received", {"device_id": bridge_device, "remote": "C3 3C", "command": "111"})
    await hass.async_block_till_done()  # no listener left


async def test_sub_devices_and_configured_bridges_are_not_offered(hass: HomeAssistant, bridge_device):
    registry = dr.async_get(hass)
    main = registry.async_update_device(bridge_device, new_identifiers={("esphome", "main")})
    registry.async_get_or_create(
        config_entry_id=next(iter(main.config_entries)),
        identifiers={("esphome", "sub")},
        name="Sub-device",
        via_device=("esphome", "main"),
    )
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert [o["value"] for o in r["data_schema"].schema["device_id"].config["options"]] == [bridge_device]
    await bridge(hass, bridge_device)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.ABORT and r["reason"] == "already_configured"


async def test_bridge_removed_while_pairing(hass: HomeAssistant, bridge_device, caplog):
    entry = await bridge(hass, bridge_device)
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "lamp"), context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.SHOW_PROGRESS
    await hass.config_entries.async_remove(entry.entry_id)
    await asyncio.sleep(0.1)  # the listening times out
    await hass.async_block_till_done()
    r = await hass.config_entries.subentries.async_configure(r["flow_id"])
    assert r["type"] == FlowResultType.ABORT and r["reason"] == "bridge_not_loaded"
    assert "Traceback" not in caplog.text and "never retrieved" not in caplog.text


async def test_timer_button_leaves_on_off_uncertain(hass: HomeAssistant, bridge_device, sent):
    entry = await office(hass, bridge_device)
    lamp = entry.runtime_data.lamps["A5 5A"]
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.office"}, blocking=True)
    L.heard(lamp.state, L.TIMER, False)  # as the (disabled by default) button does
    sent.clear()
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.office"}, blocking=True)
    assert [c.data["commands"] for c in sent] == [[L.ON]]
