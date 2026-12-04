"""Inspire lamps (2.4 GHz RF remote) through an ESPHome bridge.

The bridge sends commands with the esphome.<node>_inspire_send action and reports every remote
press with the esphome.inspire_received event. This integration keeps the lamps (one config
subentry per remote) and their assumed state.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from . import logic
from .const import CONF_REMOTE, CONF_SERVICE, EVENT_RECEIVED

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BUTTON, Platform.LIGHT]


class Lamp:
    """One lamp: its remote ID, its assumed state and the entities showing it."""

    def __init__(self, bridge: Bridge, remote: str) -> None:
        self.bridge = bridge
        self.remote = remote
        self.state = logic.LampState()
        self._listeners: list[Callable[[], None]] = []

    def listen(self, f: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(f)
        return lambda: self._listeners.remove(f)

    def notify(self) -> None:
        for f in list(self._listeners):
            f()

    def heard(self, command: int, held: bool) -> None:
        logic.heard(self.state, command, held)
        self.notify()

    async def send(self, commands: list[int]) -> None:
        if not commands:
            return
        try:
            await self.bridge.send(self.remote, commands)
        except HomeAssistantError:
            # Unknown how many of them went out.
            self.state.forget()
            raise


@dataclass
class Bridge:
    """The ESP32 that sends and listens, and the lamps it handles."""

    hass: HomeAssistant
    service: str
    lamps: dict[str, Lamp] = field(default_factory=dict)
    # Called with the remote ID of every press (pairing waits on this).
    _press_listeners: list[Callable[[str], None]] = field(default_factory=list)

    def listen_presses(self, f: Callable[[str], None]) -> Callable[[], None]:
        self._press_listeners.append(f)
        return lambda: self._press_listeners.remove(f)

    async def send(self, remote: str, commands: list[int]) -> None:
        if not self.hass.services.has_service("esphome", self.service):
            raise HomeAssistantError(f"The bridge is not available (esphome.{self.service})")
        await self.hass.services.async_call(
            "esphome", self.service, {"remote": remote, "commands": commands}, blocking=True
        )

    @callback
    def received(self, event: Event) -> None:
        try:
            remote = str(event.data["remote"]).upper()
            command = int(event.data["command"])
            held = str(event.data.get("held", "false")).lower() == "true"
        except (KeyError, ValueError):
            _LOGGER.warning("Malformed %s event: %s", EVENT_RECEIVED, event.data)
            return
        for f in list(self._press_listeners):
            f(remote)
        if (lamp := self.lamps.get(remote)) is not None:
            lamp.heard(command, held)


type InspireConfigEntry = ConfigEntry[Bridge]


async def async_setup_entry(hass: HomeAssistant, entry: InspireConfigEntry) -> bool:
    bridge = Bridge(hass, entry.data[CONF_SERVICE])
    for subentry in entry.subentries.values():
        remote = subentry.data[CONF_REMOTE]
        bridge.lamps[remote] = Lamp(bridge, remote)
    entry.runtime_data = bridge
    entry.async_on_unload(hass.bus.async_listen(EVENT_RECEIVED, bridge.received))
    # Adding or removing a lamp (subentry) reloads the entry.
    entry.async_on_unload(entry.add_update_listener(_reload))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _reload(hass: HomeAssistant, entry: InspireConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: InspireConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
