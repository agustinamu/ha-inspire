"""Single-command buttons of each lamp: night light and turn off in 30 min."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import InspireConfigEntry, Lamp, logic
from .entity import InspireEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: InspireConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    for lamp in entry.runtime_data.lamps.values():
        async_add_entities(
            [
                InspireButton(lamp, "night_light", logic.NIGHT_LIGHT, enabled=True),
                InspireButton(lamp, "timer", logic.TIMER, enabled=False),
            ],
            config_subentry_id=lamp.subentry.subentry_id,
        )


class InspireButton(InspireEntity, ButtonEntity):
    def __init__(self, lamp: Lamp, key: str, command: int, enabled: bool) -> None:
        super().__init__(lamp, key)
        self._command = command
        self._attr_translation_key = key
        self._attr_entity_registry_enabled_default = enabled

    async def async_press(self) -> None:
        self.lamp.bridge.action()  # bridge gone: fail before counting it
        # Counted before the await, like the light's plan: calls on the same lamp keep their order.
        self.lamp.heard(self._command, False)
        await self.lamp.send([self._command])
