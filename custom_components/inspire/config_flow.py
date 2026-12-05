"""Config flow: the bridge (config entry) and each lamp (subentry "lamp")."""

from __future__ import annotations

import asyncio
import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_DEVICE_ID, CONF_NAME
from homeassistant.core import Event, callback
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig

from . import bridge_devices, esphome_action, from_bridge, parse_press
from .const import CONF_REMOTE, DOMAIN, EVENT_RECEIVED, PAIRING_TIMEOUT_S, SUBENTRY_LAMP

_REMOTE_ID = re.compile(r"^\s*([0-9A-Fa-f]{2})\s*([0-9A-Fa-f]{2})\s*$")


def normalize_remote(text: str) -> str | None:
    """ "a55a" or "A5 5A" -> "A5 5A"; None if it is not two hexadecimal bytes."""
    m = _REMOTE_ID.match(text)
    return f"{m.group(1)} {m.group(2)}".upper() if m else None


class InspireConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick the bridge: an ESPHome device with the inspire_send action."""

    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        bridges: dict[str, str] = {}  # device ID -> name
        for esphome_entry in self.hass.config_entries.async_entries("esphome"):
            if esphome_action(self.hass, esphome_entry):
                for device in bridge_devices(self.hass, esphome_entry):
                    bridges[device.id] = device.name_by_user or device.name or esphome_entry.title

        if user_input is not None:
            device_id = user_input[CONF_DEVICE_ID]
            await self.async_set_unique_id(device_id)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=bridges.get(device_id, "Inspire"), data={CONF_DEVICE_ID: device_id})

        if not bridges:
            return self.async_abort(reason="no_bridge")
        configured = self._async_current_ids()
        options = [
            SelectOptionDict(value=device_id, label=name)
            for device_id, name in bridges.items()
            if device_id not in configured
        ]
        if not options:
            return self.async_abort(reason="already_configured")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_DEVICE_ID, default=options[0]["value"]): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_LAMP: LampSubentryFlow}


class LampSubentryFlow(ConfigSubentryFlow):
    """Add a lamp: wait for a press of a remote that has no lamp yet (or type its ID), then name it."""

    def __init__(self) -> None:
        self._remote: str | None = None
        self._waiting: asyncio.Task[str | None] | None = None

    def _known(self) -> set[str | None]:
        return {s.unique_id for s in self._get_entry().subentries.values()}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        entry = self.hass.config_entries.async_get_entry(self._entry_id)
        if entry is None or entry.state is not ConfigEntryState.LOADED:
            if self._waiting is not None:
                # Unloaded or removed while listening: a progress step can only end in progress_done.
                self._waiting.cancel()
                self._waiting = None
                return self.async_show_progress_done(next_step_id="bridge_gone")
            return self.async_abort(reason="bridge_not_loaded")
        if self._waiting is None:
            self._waiting = self.hass.async_create_task(self._wait_for_remote())
        if not self._waiting.done():
            return self.async_show_progress(step_id="user", progress_action="press_remote", progress_task=self._waiting)
        self._remote = self._waiting.result()
        self._waiting = None
        return self.async_show_progress_done(next_step_id="name" if self._remote else "not_heard")

    async def _wait_for_remote(self) -> str | None:
        """The first remote without a lamp heard by this bridge, or None after the timeout."""
        known = self._known()
        heard: asyncio.Future[str] = self.hass.loop.create_future()

        @callback
        def press(event: Event) -> None:
            if (p := parse_press(event.data)) and p[0] not in known and not heard.done():
                heard.set_result(p[0])

        bridge = self._get_entry().runtime_data
        stop = self.hass.bus.async_listen(EVENT_RECEIVED, press, event_filter=from_bridge(bridge.device_id))
        try:
            async with asyncio.timeout(PAIRING_TIMEOUT_S):
                return await heard
        except TimeoutError:
            return None
        finally:
            stop()

    async def async_step_bridge_gone(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_abort(reason="bridge_not_loaded")

    async def async_step_not_heard(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Nothing heard: listen again (empty field) or type the remote ID."""
        errors: dict[str, str] = {}
        if user_input is not None:
            typed = (user_input.get(CONF_REMOTE) or "").strip()
            if not typed:
                return await self.async_step_user()
            remote = normalize_remote(typed)
            if remote is None:
                errors[CONF_REMOTE] = "invalid_remote"
            elif remote in self._known():
                return self.async_abort(reason="already_configured")
            else:
                self._remote = remote
                return await self.async_step_name()
        return self.async_show_form(
            step_id="not_heard", data_schema=vol.Schema({vol.Optional(CONF_REMOTE): str}), errors=errors
        )

    async def async_step_name(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        assert self._remote is not None
        if user_input is not None:
            return self.async_create_entry(
                title=user_input[CONF_NAME], data={CONF_REMOTE: self._remote}, unique_id=self._remote
            )
        return self.async_show_form(
            step_id="name",
            data_schema=vol.Schema({vol.Required(CONF_NAME, default=f"Lamp {self._remote}"): str}),
            description_placeholders={"remote": self._remote},
        )
