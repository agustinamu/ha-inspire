"""Single-command buttons of each lamp: night light and turn off in 30 min."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import InspireConfigEntry, Lamp, logic
from .const import CONF_REMOTE
from .entity import InspireEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: InspireConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    for subentry_id, subentry in entry.subentries.items():
        lamp = entry.runtime_data.lamps[subentry.data[CONF_REMOTE]]
        async_add_entities(
            [
                InspireButton(lamp, subentry, "night_light", logic.NIGHT_LIGHT, enabled=True),
                InspireButton(lamp, subentry, "timer", logic.TIMER, enabled=False),
            ],
            config_subentry_id=subentry_id,
        )


class InspireButton(InspireEntity, ButtonEntity):
    def __init__(self, lamp: Lamp, subentry: ConfigSubentry, key: str, command: int, enabled: bool) -> None:
        super().__init__(lamp, subentry, key)
        self._command = command
        self._attr_translation_key = key
        self._attr_entity_registry_enabled_default = enabled

    async def async_press(self) -> None:
        await self.lamp.send([self._command])
        self.lamp.heard(self._command, False)
