"""Inspire lamps (2.4 GHz RF remote) through an ESPHome bridge.

The bridge is an ESPHome device that sends commands with its esphome.<node>_inspire_send action
and reports every remote press with the esphome.inspire_received event. This integration keeps
the lamps (one config subentry per remote) and their assumed state.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_DEVICE_ID, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr

from . import logic
from .const import CONF_REMOTE, DOMAIN, EVENT_RECEIVED, SERVICE_SUFFIX

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BUTTON, Platform.LIGHT]


def esphome_action(hass: HomeAssistant, esphome_entry: ConfigEntry) -> str | None:
    """The bridge action of an ESPHome config entry, or None if that device is not a bridge."""
    if not (node := esphome_entry.data.get("device_name")):
        return None
    action = f"{node.replace('-', '_')}{SERVICE_SUFFIX}"
    return action if hass.services.has_service("esphome", action) else None


def bridge_devices(hass: HomeAssistant, esphome_entry: ConfigEntry) -> list[dr.DeviceEntry]:
    """The main device of an ESPHome entry (its sub-devices have via_device: events carry the main one)."""
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), esphome_entry.entry_id)
    return [d for d in devices if d.via_device_id is None]


class BridgeUnavailable(HomeAssistantError):
    """The bridge's ESPHome device or its action is gone: nothing was sent."""


def bridge_action(hass: HomeAssistant, device_id: str) -> str | None:
    """The bridge action of an ESPHome device. It follows the node name, so it is looked up each time."""
    device = dr.async_get(hass).async_get(device_id)
    for entry_id in device.config_entries if device else ():
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry and entry.domain == "esphome" and (action := esphome_action(hass, entry)):
            return action
    return None


def parse_press(data: Mapping[str, Any]) -> tuple[str, int, bool] | None:
    """(remote, command, held) from an esphome.inspire_received event, or None if malformed."""
    try:
        return str(data["remote"]).upper(), int(data["command"]), str(data.get("held")).lower() == "true"
    except (KeyError, ValueError):
        _LOGGER.warning("Malformed %s event: %s", EVENT_RECEIVED, data)
        return None


def from_bridge(device_id: str) -> Callable[[Mapping[str, Any]], bool]:
    """Event filter: only presses heard by this bridge (several bridges may hear the same press)."""
    return callback(lambda data: data.get(CONF_DEVICE_ID) == device_id)


class Lamp:
    """One lamp: its remote ID, its assumed state and the entities showing it."""

    def __init__(self, bridge: Bridge, subentry: ConfigSubentry, state: logic.LampState, fresh: bool) -> None:
        self.bridge = bridge
        self.subentry = subentry
        self.remote: str = subentry.data[CONF_REMOTE]
        self.state = state
        self.fresh = fresh  # first setup since Home Assistant started: restore what was last shown
        self._listeners: list[Callable[[], None]] = []

    def listen(self, f: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(f)
        return lambda: self._listeners.remove(f)

    def notify(self) -> None:
        for f in list(self._listeners):
            f()

    def heard(self, command: int, held: bool) -> None:
        before = dataclasses.replace(self.state)
        logic.heard(self.state, command, held)
        if self.state != before:
            self.notify()

    async def send(self, commands: list[int]) -> None:
        if not commands:
            return
        try:
            await self.bridge.send(self.remote, commands)
        except Exception:
            # Unknown how many of them went out.
            self.state.forget()
            raise


@dataclass
class Bridge:
    """The ESPHome device that sends and listens, and the lamps it handles."""

    hass: HomeAssistant
    device_id: str
    lamps: dict[str, Lamp] = field(default_factory=dict)

    def action(self) -> str:
        """The bridge action; raises before anything is sent (or counted) if the bridge is gone."""
        if (action := bridge_action(self.hass, self.device_id)) is None:
            raise BridgeUnavailable(translation_domain=DOMAIN, translation_key="bridge_unavailable")
        return action

    async def send(self, remote: str, commands: list[int]) -> None:
        await self.hass.services.async_call(
            "esphome", self.action(), {"remote": remote, "commands": commands}, blocking=True
        )

    @callback
    def received(self, event: Event) -> None:
        if (press := parse_press(event.data)) and (lamp := self.lamps.get(press[0])):
            lamp.heard(press[1], press[2])


type InspireConfigEntry = ConfigEntry[Bridge]


async def async_setup_entry(hass: HomeAssistant, entry: InspireConfigEntry) -> bool:
    bridge = Bridge(hass, entry.data[CONF_DEVICE_ID])
    # Lamp states outlive the entry: adding or renaming a lamp reloads the entry, and that must not
    # make the other lamps uncertain.
    states: dict[tuple[str, str], logic.LampState] = hass.data.setdefault(DOMAIN, {})
    for subentry in entry.subentries.values():
        key = (entry.entry_id, subentry.data[CONF_REMOTE])
        fresh = key not in states
        lamp = Lamp(bridge, subentry, states.setdefault(key, logic.LampState()), fresh)
        bridge.lamps[lamp.remote] = lamp
    for key in [k for k in states if k[0] == entry.entry_id and k[1] not in bridge.lamps]:
        del states[key]  # lamp removed
    entry.runtime_data = bridge
    entry.async_on_unload(
        hass.bus.async_listen(EVENT_RECEIVED, bridge.received, event_filter=from_bridge(bridge.device_id))
    )
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _reload(hass: HomeAssistant, entry: InspireConfigEntry) -> None:
    """A lamp (subentry) was added, removed or renamed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: InspireConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    states = hass.data.get(DOMAIN, {})
    for key in [k for k in states if k[0] == entry.entry_id]:
        del states[key]


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Version 1 stored the bridge action name; version 2 stores the bridge's ESPHome device."""
    if entry.version > 1:
        return True
    action = entry.data.get("service")
    for esphome_entry in hass.config_entries.async_entries("esphome"):
        node = esphome_entry.data.get("device_name")
        if node and f"{node.replace('-', '_')}{SERVICE_SUFFIX}" == action:
            if device := next(iter(bridge_devices(hass, esphome_entry)), None):
                hass.config_entries.async_update_entry(
                    entry, data={CONF_DEVICE_ID: device.id}, unique_id=device.id, version=2
                )
                return True
    _LOGGER.error("No ESPHome device for bridge action %s: remove the bridge and add it again", action)
    return False
