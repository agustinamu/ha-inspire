"""The integration in a test Home Assistant: bridge setup, pairing, light and buttons."""

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.inspire import logic as L
from custom_components.inspire.const import DOMAIN, EVENT_RECEIVED

from .conftest import SERVICE


def hear(hass, remote, command, held=False):
    hass.bus.async_fire(
        EVENT_RECEIVED, {"device_id": "x", "remote": remote, "command": str(command), "held": str(held).lower()}
    )


async def bridge(hass) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={"service": SERVICE}, unique_id=SERVICE)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def add_lamp(hass, entry, name, remote=None, heard=None):
    """ "Add lamp": press `heard` while it listens, or let it time out and type `remote`."""
    r = await hass.config_entries.subentries.async_init((entry.entry_id, "lamp"), context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.SHOW_PROGRESS and r["progress_action"] == "press_remote"
    if heard:
        hear(hass, heard, L.ON)
    await hass.async_block_till_done()
    r = await hass.config_entries.subentries.async_configure(r["flow_id"])
    if r["type"] == FlowResultType.FORM and r["step_id"] == "not_heard" and remote:
        r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"remote": remote})
    if r["type"] != FlowResultType.FORM or r["step_id"] != "name":
        return r
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": name})
    await hass.async_block_till_done()
    return r


async def test_no_bridge_aborts(hass: HomeAssistant):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.ABORT and r["reason"] == "no_bridge"


async def test_bridge_setup(hass: HomeAssistant, sent):
    MockConfigEntry(domain="esphome", title="Lamps bridge", data={"device_name": "inspire"}).add_to_hass(hass)
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert r["type"] == FlowResultType.FORM
    options = r["data_schema"].schema["service"].config["options"]
    assert options == [{"value": SERVICE, "label": "Lamps bridge (inspire)"}]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"service": SERVICE})
    assert r["type"] == FlowResultType.CREATE_ENTRY and r["title"] == "Lamps bridge"


async def test_pair_by_pressing_the_remote(hass: HomeAssistant, sent):
    entry = await bridge(hass)
    r = await add_lamp(hass, entry, "Office", heard="A5 5A")
    assert r["type"] == FlowResultType.CREATE_ENTRY
    assert hass.states.get("light.office") is not None
    assert hass.states.get("button.office_night_light") is not None
    reg = er.async_get(hass)
    timer = reg.async_get_entity_id("button", DOMAIN, f"{next(iter(entry.subentries))}_timer")
    assert reg.async_get(timer).disabled  # disabled by default
    # A remote that already has a lamp is ignored while listening; typing it aborts.
    r = await add_lamp(hass, entry, "Other", heard="A5 5A")
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "not_heard"
    r = await add_lamp(hass, entry, "Other", remote="a55a")
    assert r["type"] == FlowResultType.ABORT and r["reason"] == "already_configured"


async def test_nothing_heard_then_typed_id(hass: HomeAssistant, sent):
    entry = await bridge(hass)
    r = await add_lamp(hass, entry, "X")
    assert r["type"] == FlowResultType.FORM and r["step_id"] == "not_heard"
    # Empty field: listen again.
    r = await hass.config_entries.subentries.async_configure(r["flow_id"], {})
    assert r["type"] == FlowResultType.SHOW_PROGRESS
    r = await add_lamp(hass, entry, "X", remote="hello")
    assert r["errors"] == {"remote": "invalid_remote"}
    r = await add_lamp(hass, entry, "Living room", remote="c33c")
    assert r["type"] == FlowResultType.CREATE_ENTRY
    assert next(iter(entry.subentries.values())).data["remote"] == "C3 3C"


async def test_light_sends_the_plan_and_follows_the_remote(hass: HomeAssistant, sent):
    entry = await bridge(hass)
    await add_lamp(hass, entry, "Office", remote="A5 5A")
    await hass.services.async_call(
        "light", "turn_on", {"entity_id": "light.office", "brightness": 128, "color_temp_kelvin": 2700}, blocking=True
    )
    assert [c.data for c in sent] == [{"remote": "A5 5A", "commands": L.plan(L.LampState(), True, 4, 1)}]
    s = hass.states.get("light.office")
    assert s.state == "on" and s.attributes["brightness"] == 128 and s.attributes["color_temp_kelvin"] == 2700

    hear(hass, "A5 5A", L.BRIGHTER)
    await hass.async_block_till_done()
    assert hass.states.get("light.office").attributes["brightness"] == round(5 / 8 * 255)
    hear(hass, "A5 5A", L.NIGHT_LIGHT)
    await hass.async_block_till_done()
    assert hass.states.get("light.office").attributes["brightness"] == 5
    hear(hass, "AA BB", L.OFF)  # another remote
    await hass.async_block_till_done()
    assert hass.states.get("light.office").state == "on"

    sent.clear()
    await hass.services.async_call("light", "turn_off", {"entity_id": "light.office"}, blocking=True)
    assert [c.data["commands"] for c in sent] == [[L.OFF]]
    assert hass.states.get("light.office").state == "off"


async def test_night_light_button(hass: HomeAssistant, sent):
    entry = await bridge(hass)
    await add_lamp(hass, entry, "Office", remote="A5 5A")
    await hass.services.async_call("light", "turn_on", {"entity_id": "light.office"}, blocking=True)
    sent.clear()
    await hass.services.async_call("button", "press", {"entity_id": "button.office_night_light"}, blocking=True)
    assert [c.data["commands"] for c in sent] == [[L.NIGHT_LIGHT]]
    assert hass.states.get("light.office").attributes["brightness"] == 5


async def test_bridge_offline_raises_and_forgets(hass: HomeAssistant, sent):
    entry = await bridge(hass)
    await add_lamp(hass, entry, "Office", remote="A5 5A")
    hass.services.async_remove("esphome", SERVICE)
    try:
        await hass.services.async_call("light", "turn_on", {"entity_id": "light.office"}, blocking=True)
        raise AssertionError("expected an error")
    except Exception as err:
        assert "not available" in str(err)
    assert entry.runtime_data.lamps["A5 5A"].state.on_uncertain
