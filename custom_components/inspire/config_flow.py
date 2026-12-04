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
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectOptionDict, SelectSelector, SelectSelectorConfig

from .const import CONF_REMOTE, CONF_SERVICE, DOMAIN, PAIRING_TIMEOUT_S, SERVICE_SUFFIX, SUBENTRY_LAMP

_REMOTE_ID = re.compile(r"^\s*([0-9A-Fa-f]{2})\s*([0-9A-Fa-f]{2})\s*$")


def normalize_remote(text: str) -> str | None:
    """ "a55a" or "A5 5A" -> "A5 5A"; None if it is not two hexadecimal bytes."""
    m = _REMOTE_ID.match(text or "")
    return f"{m.group(1)} {m.group(2)}".upper() if m else None


class InspireConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick the bridge: an esphome.*_inspire_send action."""

    VERSION = 1

    def _device_names(self) -> dict[str, str]:
        """ESPHome node name -> the device's name in Home Assistant."""
        return {
            e.data["device_name"]: e.title
            for e in self.hass.config_entries.async_entries("esphome")
            if e.data.get("device_name")
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        names = self._device_names()
        if user_input is not None:
            service = user_input[CONF_SERVICE]
            await self.async_set_unique_id(service)
            self._abort_if_unique_id_configured()
            node = service.removesuffix(SERVICE_SUFFIX)
            return self.async_create_entry(title=names.get(node, node), data={CONF_SERVICE: service})

        services = sorted(
            s for s in self.hass.services.async_services_for_domain("esphome") if s.endswith(SERVICE_SUFFIX)
        )
        if not services:
            return self.async_abort(reason="no_bridge")
        options = []
        for service in services:
            node = service.removesuffix(SERVICE_SUFFIX)
            label = f"{names[node]} ({node})" if node in names else node
            options.append(SelectOptionDict(value=service, label=label))
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_SERVICE, default=services[0]): SelectSelector(SelectSelectorConfig(options=options))}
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
        if self._get_entry().state is not ConfigEntryState.LOADED:
            return self.async_abort(reason="bridge_not_loaded")
        if self._waiting is None:
            self._waiting = self.hass.async_create_task(self._wait_for_remote())
        if not self._waiting.done():
            return self.async_show_progress(step_id="user", progress_action="press_remote", progress_task=self._waiting)
        self._remote = self._waiting.result()
        self._waiting = None
        return self.async_show_progress_done(next_step_id="name" if self._remote else "not_heard")

    async def _wait_for_remote(self) -> str | None:
        known = self._known()
        heard: asyncio.Future[str] = self.hass.loop.create_future()

        def press(remote: str) -> None:
            if remote not in known and not heard.done():
                heard.set_result(remote)

        stop = self._get_entry().runtime_data.listen_presses(press)
        try:
            async with asyncio.timeout(PAIRING_TIMEOUT_S):
                return await heard
        except TimeoutError:
            return None
        finally:
            stop()

    async def async_step_not_heard(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        """Nothing heard: try again (empty field) or type the remote ID."""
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
