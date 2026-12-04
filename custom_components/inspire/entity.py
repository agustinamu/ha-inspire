"""Base for the entities of one lamp: one device per subentry."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import Lamp
from .const import DOMAIN


class InspireEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, lamp: Lamp, subentry: ConfigSubentry, key: str) -> None:
        self.lamp = lamp
        self._attr_unique_id = f"{subentry.subentry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, subentry.subentry_id)},
            name=subentry.title,
            manufacturer="Inspire",
            model="Lamp with 2.4 GHz RF remote",
            serial_number=lamp.remote,
        )
