"""Config flow: the bridge (config entry) and each lamp (subentry "lamp")."""

from __future__ import annotations

import re
import time
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig

from .const import CONF_REMOTE, CONF_SERVICE, DOMAIN, PAIRING_WINDOW_S, SERVICE_SUFFIX, SUBENTRY_LAMP

_REMOTE_ID = re.compile(r"^\s*([0-9A-Fa-f]{2})\s*([0-9A-Fa-f]{2})\s*$")


def normalize_remote(text: str) -> str | None:
    """ "a55a" or "A5 5A" -> "A5 5A"; None if it is not two hexadecimal bytes."""
    m = _REMOTE_ID.match(text or "")
    return f"{m.group(1)} {m.group(2)}".upper() if m else None


class InspireConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick the bridge: an esphome.*_inspire_send action."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            service = user_input[CONF_SERVICE]
            await self.async_set_unique_id(service)
            self._abort_if_unique_id_configured()
            node = service.removesuffix(SERVICE_SUFFIX)
            return self.async_create_entry(title=f"Bridge {node}", data={CONF_SERVICE: service})

        services = sorted(
            s for s in self.hass.services.async_services_for_domain("esphome") if s.endswith(SERVICE_SUFFIX)
        )
        if not services:
            return self.async_abort(reason="no_bridge")
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SERVICE, default=services[0]): SelectSelector(
                        SelectSelectorConfig(options=services)
                    )
                }
            ),
        )

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_LAMP: LampSubentryFlow}


class LampSubentryFlow(ConfigSubentryFlow):
    """Add a lamp: press its remote (or type the ID) and give it a name."""

    def __init__(self) -> None:
        self._remote: str | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            typed = (user_input.get(CONF_REMOTE) or "").strip()
            if typed:
                remote = normalize_remote(typed)
                if remote is None:
                    errors[CONF_REMOTE] = "invalid_remote"
            else:
                remote = self._recently_heard()
                if remote is None:
                    errors["base"] = "nothing_heard"
            if not errors:
                if any(s.unique_id == remote for s in self._get_entry().subentries.values()):
                    return self.async_abort(reason="already_configured")
                self._remote = remote
                return await self.async_step_name()
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema({vol.Optional(CONF_REMOTE): str}), errors=errors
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

    def _recently_heard(self) -> str | None:
        bridge = getattr(self._get_entry(), "runtime_data", None)
        if bridge is None or bridge.last_heard is None:
            return None
        remote, when = bridge.last_heard
        return remote if time.monotonic() - when <= PAIRING_WINDOW_S else None
