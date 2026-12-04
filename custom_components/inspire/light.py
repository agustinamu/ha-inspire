"""The light of each lamp: colour temperature with assumed state."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN, ColorMode, LightEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import InspireConfigEntry, Lamp, logic
from .const import CONF_REMOTE
from .entity import InspireEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: InspireConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    for subentry_id, subentry in entry.subentries.items():
        lamp = entry.runtime_data.lamps[subentry.data[CONF_REMOTE]]
        async_add_entities([InspireLight(lamp, subentry)], config_subentry_id=subentry_id)


class InspireLight(InspireEntity, LightEntity, RestoreEntity):
    _attr_name = None  # the light is the device
    _attr_assumed_state = True
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = logic.KELVIN_WARMEST
    _attr_max_color_temp_kelvin = logic.KELVIN_COOLEST

    def __init__(self, lamp: Lamp, subentry: ConfigSubentry) -> None:
        super().__init__(lamp, subentry, "light")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            # What was last shown, as an uncertain starting point (the first change saturates).
            s = self.lamp.state
            s.on = last.state == STATE_ON
            if (b := last.attributes.get(ATTR_BRIGHTNESS)) is not None:
                s.brightness = logic.brightness_step(b / 255)
            if (k := last.attributes.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
                s.color = logic.color_step(k)
            s.forget()
        self.async_on_remove(self.lamp.listen(self._updated))

    @callback
    def _updated(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self.lamp.state.on

    @property
    def brightness(self) -> int:
        return max(1, round(logic.brightness_of(self.lamp.state.brightness) * 255))

    @property
    def color_temp_kelvin(self) -> int:
        return logic.kelvin_of(self.lamp.state.color)

    async def async_turn_on(self, **kwargs: Any) -> None:
        s = self.lamp.state
        brightness = logic.brightness_step(kwargs[ATTR_BRIGHTNESS] / 255) if ATTR_BRIGHTNESS in kwargs else s.brightness
        color = logic.color_step(kwargs[ATTR_COLOR_TEMP_KELVIN]) if ATTR_COLOR_TEMP_KELVIN in kwargs else s.color
        await self._go(True, brightness, color)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._go(False, self.lamp.state.brightness, self.lamp.state.color)

    async def _go(self, turn_on: bool, brightness: int, color: int) -> None:
        commands = logic.plan(self.lamp.state, turn_on, brightness, color)
        try:
            await self.lamp.send(commands)
        finally:
            self.lamp.notify()
