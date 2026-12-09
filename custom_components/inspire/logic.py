"""Assumed state of an Inspire lamp and the relative commands that reach a target.

Pure Python, no Home Assistant imports (tested in tests/test_logic.py). The bridge only sends and
listens: this is the only place that counts the lamp's state.

The lamp never reports its state and the remote only sends steps ("a bit brighter"), so the state
is counted: 8 brightness steps and 10 colour-temperature steps. When an axis is unknown (after a
restart, a held button or the colour cycle button), it is marked uncertain and the next change first
saturates against the nearest end and counts from there.

The brightness cycle button goes to the next of 25/50/75/100 % at least two steps up (from 100 %
back to 25 %, from night light to 50 %): it follows from the brightness, so it is counted. The
colour cycle button goes warm, neutral, cool, warm... by a position the lamp keeps to itself, not
by the colour it shows: the next one is only a guess and the axis stays uncertain.

Night light ("moon" button) is brightness 0: dimmer than step 1 and fully warm. With the lamp off,
the moon button does nothing; from night light, "brighter" goes to step 1.
"""

from __future__ import annotations

from dataclasses import dataclass

# Commands: first byte of the radio frame.
OFF = 0x60
TIMER = 0x61  # turns the lamp off after 30 min
NIGHT_LIGHT = 0x62
BRIGHTNESS_CYCLE = 0x63
COLOR_CYCLE = 0x64
DIMMER = 0x65
BRIGHTER = 0x66
WARMER = 0x69
COOLER = 0x6A
ON = 0x6F

BRIGHTNESS_STEPS = 8  # 1 = dimmest
NIGHT = 0  # brightness step of the night light
COLOR_STEPS = 10  # 1 = warmest
MARGIN = 2  # extra presses when saturating

BRIGHTNESS_PRESETS = (2, 4, 6, 8)  # the brightness cycle: 25, 50, 75, 100 %
BRIGHTNESS_CYCLE_SEEN = (NIGHT, 2, 3, 4, 5, 6, 8)  # steps it was observed from (1 and 7 follow the rule)
COLOR_PRESETS = (1, 6, COLOR_STEPS)  # the colour cycle: warm (2700 K), neutral (~4000 K), cool


@dataclass
class LampState:
    on: bool = False
    brightness: int = BRIGHTNESS_STEPS
    color: int = COLOR_STEPS // 2
    on_uncertain: bool = True
    brightness_uncertain: bool = True
    color_uncertain: bool = True

    def forget(self) -> None:
        """Mark everything uncertain (restart, lost commands)."""
        self.on_uncertain = self.brightness_uncertain = self.color_uncertain = True


def _clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(v, hi))


def _axis(commands: list[int], current: int, uncertain: bool, target: int, steps: int, up: int, down: int) -> int:
    """Move one axis from `current` to `target`; return the new value (no longer uncertain)."""
    target = _clamp(target, 1, steps)
    if not uncertain and target == current:
        return current
    if uncertain:
        # Saturate against the end nearest to the target, then count from there.
        if target <= (steps + 1) // 2:
            commands += [down] * (steps - 1 + MARGIN) + [up] * (target - 1)
        else:
            commands += [up] * (steps - 1 + MARGIN) + [down] * (steps - target)
    elif target == 1:
        commands += [down] * (current - 1 + MARGIN)  # to the end with margin: fixes drift
    elif target == steps:
        commands += [up] * (steps - current + MARGIN)
    elif target > current:
        commands += [up] * (target - current)
    else:
        commands += [down] * (current - target)
    return target


def plan(state: LampState, turn_on: bool, brightness: int | None = None, color: int | None = None) -> list[int]:
    """Commands that take the lamp to the target. Updates `state` as if they had been sent.

    An axis given as None is left alone (with its uncertainty): a plain "on" must not drive an
    uncertain lamp to whatever was last shown. Turning off only sends "off". "On" and "off" are always
    sent when asked for, even if the state says so already: that resyncs a lamp that drifted.
    """
    commands: list[int] = []
    if not turn_on:
        commands.append(OFF)
        state.on = False
        state.on_uncertain = False
        if state.brightness == NIGHT:
            state.brightness_uncertain = True  # unknown whether it comes back in night light
        return commands
    if not state.on or state.on_uncertain:
        commands.append(ON)
    state.on = True
    state.on_uncertain = False
    if brightness is None and state.brightness == NIGHT:
        brightness = NIGHT  # stays in night light, where the colour cannot be chosen
    if brightness == NIGHT:
        # The colour cannot be chosen in night light, and it is unknown which one it returns to.
        if state.brightness != NIGHT or state.brightness_uncertain:
            commands.append(NIGHT_LIGHT)
        state.brightness = NIGHT
        state.brightness_uncertain = False
        state.color = 1
        state.color_uncertain = True
        return commands or [ON]
    if brightness is not None:
        if state.brightness == NIGHT:
            # From night light "brighter" goes to step 1. If it is not in night light after all, this
            # is one more step on an uncertain axis, which saturates anyway.
            commands.append(BRIGHTER)
            state.brightness = 1
        state.brightness = _axis(
            commands, state.brightness, state.brightness_uncertain, brightness, BRIGHTNESS_STEPS, BRIGHTER, DIMMER
        )
        state.brightness_uncertain = False
    if color is not None:
        state.color = _axis(commands, state.color, state.color_uncertain, color, COLOR_STEPS, COOLER, WARMER)
        state.color_uncertain = False
    return commands or [ON]


def apply(state: LampState, command: int) -> None:
    """A command heard from the original remote (or a single button sent by us): update `state`."""
    if command == ON:
        state.on = True
        state.on_uncertain = False
    elif command == OFF:
        state.on = False
        state.on_uncertain = False
        if state.brightness == NIGHT:
            state.brightness_uncertain = True  # unknown whether it comes back in night light
    elif command == BRIGHTER:
        state.brightness = _clamp(state.brightness + 1, 1, BRIGHTNESS_STEPS)  # from night light: step 1
    elif command == DIMMER:
        if state.brightness == NIGHT:
            state.brightness_uncertain = True  # not observed
        state.brightness = _clamp(state.brightness - 1, 1, BRIGHTNESS_STEPS)
    elif command in (COOLER, WARMER):
        if state.brightness == NIGHT:  # not observed: it may leave night light
            state.brightness_uncertain = True
            state.color_uncertain = True
        state.color = _clamp(state.color + (1 if command == COOLER else -1), 1, COLOR_STEPS)
    elif command == BRIGHTNESS_CYCLE:
        if not state.on and not state.on_uncertain:
            state.brightness_uncertain = True  # not observed with the lamp off
            return
        start = state.brightness
        if start == NIGHT:
            state.brightness = BRIGHTNESS_PRESETS[1]
        else:
            state.brightness = next((p for p in BRIGHTNESS_PRESETS if p >= start + 2), BRIGHTNESS_PRESETS[0])
        if start not in BRIGHTNESS_CYCLE_SEEN:
            state.brightness_uncertain = True
    elif command == COLOR_CYCLE:
        if state.brightness == NIGHT:  # not observed: it may leave night light
            state.brightness_uncertain = True
        # Shown: the preset after the nearest one. A guess (see above): the axis stays uncertain.
        nearest = min(range(len(COLOR_PRESETS)), key=lambda i: abs(COLOR_PRESETS[i] - state.color))
        state.color = COLOR_PRESETS[(nearest + 1) % len(COLOR_PRESETS)]
        state.color_uncertain = True
    elif command == NIGHT_LIGHT:
        if not state.on and not state.on_uncertain:
            return  # off: nothing happens
        # On/off uncertain (after a restart): assume on, which is when night light is used. On/off
        # stays uncertain, so the next change from HA sends "on" just in case.
        state.on = True
        state.brightness = NIGHT
        state.brightness_uncertain = False
        state.color = 1
        state.color_uncertain = True  # unknown which colour it returns to
    elif command == TIMER:
        # It turns itself off in 30 min (and a second press may cancel that): from now on, unknown.
        state.on_uncertain = True


def heard(state: LampState, command: int, held: bool) -> None:
    """A remote press. Holding brighter/dimmer or warmer/cooler moves in finer steps than a tap,
    which cannot be counted: that axis becomes uncertain."""
    if held and command in (BRIGHTER, DIMMER):
        state.brightness_uncertain = True
    elif held and command in (COOLER, WARMER):
        state.color_uncertain = True
    else:
        apply(state, command)


# Home Assistant values. Colour temperature is approximate: 6500 K to 2700 K.
KELVIN_COOLEST = 6500
KELVIN_WARMEST = 2700
_MIREDS_COOLEST = 1e6 / KELVIN_COOLEST
_MIREDS_WARMEST = 1e6 / KELVIN_WARMEST
NIGHT_BRIGHTNESS = 0.02  # how night light is shown (fraction of 1)


def _round(x: float) -> int:
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)


def brightness_step(fraction: float) -> int:
    """HA brightness (0-1) to a step. Below half a step (under ~6 %): night light."""
    return _clamp(_round(fraction * BRIGHTNESS_STEPS), NIGHT, BRIGHTNESS_STEPS)


def color_step(kelvin: float) -> int:
    mireds = 1e6 / kelvin
    f = (_MIREDS_WARMEST - mireds) / (_MIREDS_WARMEST - _MIREDS_COOLEST)
    return _clamp(1 + _round(f * (COLOR_STEPS - 1)), 1, COLOR_STEPS)


def brightness_of(step: int) -> float:
    return NIGHT_BRIGHTNESS if step == NIGHT else step / BRIGHTNESS_STEPS


def kelvin_of(step: int) -> int:
    mireds = _MIREDS_WARMEST - (step - 1) / (COLOR_STEPS - 1) * (_MIREDS_WARMEST - _MIREDS_COOLEST)
    return _round(1e6 / mireds)
