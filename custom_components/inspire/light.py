"""The light of each lamp: colour temperature with assumed state."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN, ColorMode, LightEntity
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoredExtraData, RestoreEntity

from . import InspireConfigEntry, Lamp, logic
from .entity import InspireEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: InspireConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    for lamp in entry.runtime_data.lamps.values():
        async_add_entities([InspireLight(lamp)], config_subentry_id=lamp.subentry.subentry_id)


class InspireLight(InspireEntity, LightEntity, RestoreEntity):
    _attr_name = None  # the light is the device
    _attr_assumed_state = True
    _attr_color_mode = ColorMode.COLOR_TEMP
    _attr_supported_color_modes = {ColorMode.COLOR_TEMP}
    _attr_min_color_temp_kelvin = logic.KELVIN_WARMEST
    _attr_max_color_temp_kelvin = logic.KELVIN_COOLEST

    def __init__(self, lamp: Lamp) -> None:
        super().__init__(lamp, "light")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if self.lamp.fresh and (last := await self.async_get_last_state()) is not None:
            # After a restart: what was last shown, as an uncertain starting point (the first change
            # saturates). On a reload the state in memory is still good.
            s = self.lamp.state
            s.on = last.state == STATE_ON
            # The steps are kept as extra data: the state's attributes are empty while it is off.
            extra = await self.async_get_last_extra_data()
            steps = extra.as_dict() if extra else {}
            if isinstance(b := steps.get("brightness"), int):
                s.brightness = max(logic.NIGHT, min(b, logic.BRIGHTNESS_STEPS))
            elif (b := last.attributes.get(ATTR_BRIGHTNESS)) is not None:
                s.brightness = logic.brightness_step(b / 255)
            if isinstance(c := steps.get("color"), int):
                s.color = max(1, min(c, logic.COLOR_STEPS))
            elif (k := last.attributes.get(ATTR_COLOR_TEMP_KELVIN)) is not None:
                s.color = logic.color_step(k)
            s.forget()
        self.lamp.fresh = False  # re-added (entity ID renamed): what is in memory is newer
        self.async_on_remove(self.lamp.listen(self.async_write_ha_state))

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        return RestoredExtraData({"brightness": self.lamp.state.brightness, "color": self.lamp.state.color})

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
        brightness = logic.brightness_step(kwargs[ATTR_BRIGHTNESS] / 255) if ATTR_BRIGHTNESS in kwargs else None
        color = logic.color_step(kwargs[ATTR_COLOR_TEMP_KELVIN]) if ATTR_COLOR_TEMP_KELVIN in kwargs else None
        await self._go(True, brightness, color)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._go(False)

    async def _go(self, turn_on: bool, brightness: int | None = None, color: int | None = None) -> None:
        self.lamp.bridge.action()  # bridge gone: fail before the state counts commands never sent
        commands = logic.plan(self.lamp.state, turn_on, brightness, color)
        try:
            await self.lamp.send(commands)
        finally:
            self.lamp.notify()
