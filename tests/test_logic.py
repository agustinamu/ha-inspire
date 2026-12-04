"""Assumed-state logic, without Home Assistant. Same cases as test_estado.cpp of the ESPHome component."""

import importlib.util
import pathlib
import sys

_path = pathlib.Path(__file__).parents[1] / "custom_components" / "inspire" / "logic.py"
_spec = importlib.util.spec_from_file_location("inspire_logic", _path)
L = importlib.util.module_from_spec(_spec)
sys.modules["inspire_logic"] = L  # needed by dataclass
_spec.loader.exec_module(L)


def known(on, b, c):
    return L.LampState(on, b, c, False, False, False)


def test_uncertain_saturates_then_counts():
    s = L.LampState()
    p = L.plan(s, True, 3, 9)
    assert p[0] == L.ON
    assert p.count(L.DIMMER) == L.BRIGHTNESS_STEPS - 1 + L.MARGIN and p.count(L.BRIGHTER) == 2
    assert p.count(L.COOLER) == L.COLOR_STEPS - 1 + L.MARGIN and p.count(L.WARMER) == 1
    assert (s.brightness, s.color, s.brightness_uncertain, s.color_uncertain) == (3, 9, False, False)
    assert L.plan(s, True, 3, 9) == []


def test_known_counts_steps():
    s = known(True, 3, 5)
    assert L.plan(s, True, 6, 5) == [L.BRIGHTER] * 3
    p = L.plan(s, True, 2, 4)
    assert len(p) == 5 and p.count(L.DIMMER) == 4 and p.count(L.WARMER) == 1


def test_end_with_margin():
    p = L.plan(known(True, 3, 5), True, 1, 10)
    assert p.count(L.DIMMER) == 2 + L.MARGIN and p.count(L.COOLER) == 5 + L.MARGIN


def test_off_and_on():
    s = known(True, 4, 4)
    assert L.plan(s, False, 8, 1) == [L.OFF]
    assert L.plan(s, False, 8, 1) == []
    assert L.plan(s, True, 4, 4) == [L.ON]


def test_off_with_uncertain_power_sends_off():
    assert L.plan(L.LampState(), False, 1, 1) == [L.OFF]


def test_heard_from_remote():
    s = known(True, 7, 5)
    L.apply(s, L.BRIGHTER)
    L.apply(s, L.BRIGHTER)
    assert s.brightness == 8
    L.apply(s, L.OFF)
    assert not s.on
    L.apply(s, L.COLOR_CYCLE)
    assert s.color_uncertain and not s.brightness_uncertain
    L.apply(s, L.NIGHT_LIGHT)  # off: nothing
    assert not s.on and not s.on_uncertain and s.brightness == 8


def test_night_light_then_brighter():
    s = known(True, 5, 7)
    L.apply(s, L.NIGHT_LIGHT)
    assert (s.brightness, s.brightness_uncertain, s.color, s.color_uncertain) == (L.NIGHT, False, 1, True)
    L.apply(s, L.BRIGHTER)
    assert s.brightness == 1 and not s.brightness_uncertain


def test_from_night_light_to_brightness_4():
    s = known(True, 5, 7)
    L.apply(s, L.NIGHT_LIGHT)
    p = L.plan(s, True, 4, 1)
    assert p[0] == L.BRIGHTER and p.count(L.BRIGHTER) == 4 and p.count(L.DIMMER) == 0
    assert p.count(L.WARMER) == L.COLOR_STEPS - 1 + L.MARGIN


def test_ask_for_night_light():
    s = known(False, 5, 7)
    assert L.plan(s, True, L.NIGHT, 3) == [L.ON, L.NIGHT_LIGHT]
    assert L.plan(s, True, L.NIGHT, 9) == []


def test_night_light_after_restart():
    s = L.LampState()
    L.apply(s, L.NIGHT_LIGHT)
    assert s.on and s.on_uncertain and s.brightness == L.NIGHT and not s.brightness_uncertain
    p = L.plan(s, True, 6, 5)
    assert p[:2] == [L.ON, L.BRIGHTER] and p.count(L.BRIGHTER) == 6 and p.count(L.DIMMER) == 0


def test_in_sync_after_hearing():
    s = known(True, 5, 5)
    L.apply(s, L.DIMMER)
    assert L.plan(s, True, 4, 5) == []


def test_held_makes_axis_uncertain():
    s = known(True, 5, 5)
    L.heard(s, L.BRIGHTER, True)
    assert s.brightness == 5 and s.brightness_uncertain and not s.color_uncertain
    L.heard(s, L.COOLER, True)
    assert s.color == 5 and s.color_uncertain


def test_conversions():
    assert L.brightness_step(1.0) == 8 and L.brightness_step(0.5) == 4
    assert L.brightness_step(0.05) == L.NIGHT and L.brightness_step(0.07) == 1
    for step in range(L.NIGHT, L.BRIGHTNESS_STEPS + 1):
        assert L.brightness_step(L.brightness_of(step)) == step
    for step in range(1, L.COLOR_STEPS + 1):
        assert L.color_step(L.kelvin_of(step)) == step
    assert L.color_step(L.KELVIN_WARMEST) == 1 and L.color_step(L.KELVIN_COOLEST) == L.COLOR_STEPS
