"""Assumed-state logic (logic.py uses no Home Assistant)."""

from custom_components.inspire import logic as L


def known(on, b, c):
    return L.LampState(on, b, c, False, False, False)


def test_uncertain_saturates_then_counts():
    s = L.LampState()
    p = L.plan(s, True, 3, 9)
    assert p[0] == L.ON
    assert p.count(L.DIMMER) == L.BRIGHTNESS_STEPS - 1 + L.MARGIN and p.count(L.BRIGHTER) == 2
    assert p.count(L.COOLER) == L.COLOR_STEPS - 1 + L.MARGIN and p.count(L.WARMER) == 1
    assert (s.brightness, s.color, s.brightness_uncertain, s.color_uncertain) == (3, 9, False, False)
    assert L.plan(s, True, 3, 9) == [L.ON]  # asked for: sent again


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
    assert L.plan(s, False) == [L.OFF]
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


def test_brightness_cycle_is_counted():
    s = known(True, 8, 5)
    seen = []
    for _ in range(5):  # from 100 %, five presses end at 25 % (observed)
        L.apply(s, L.BRIGHTNESS_CYCLE)
        seen.append(s.brightness)
    assert seen == [2, 4, 6, 8, 2] and not s.brightness_uncertain and s.color == 5
    for start, after in ((3, 6), (5, 8), (L.NIGHT, 4)):  # 38 % -> 75 %, 63 % -> 100 %, night -> 50 % (observed)
        s = known(True, start, 5)
        L.apply(s, L.BRIGHTNESS_CYCLE)
        assert (s.brightness, s.brightness_uncertain) == (after, False)
    for start, after in ((1, 4), (7, 2)):  # not observed: the rule, but uncertain
        s = known(True, start, 5)
        L.apply(s, L.BRIGHTNESS_CYCLE)
        assert (s.brightness, s.brightness_uncertain) == (after, True)
    s = known(False, 8, 5)  # off: not observed
    L.apply(s, L.BRIGHTNESS_CYCLE)
    assert (s.brightness, s.brightness_uncertain) == (8, True)
    s = L.LampState()  # uncertain stays uncertain, but shows the guess
    L.apply(s, L.BRIGHTNESS_CYCLE)
    assert s.brightness_uncertain


def test_colour_cycle_shows_a_guess():
    s = known(True, 6, 1)
    shown = []
    for _ in range(4):
        L.apply(s, L.COLOR_CYCLE)
        shown.append(s.color)
    assert shown == [6, 10, 1, 6] and s.color_uncertain and not s.brightness_uncertain
    s = known(True, 6, 9)  # nearest preset: cool, so warm next
    L.apply(s, L.COLOR_CYCLE)
    assert s.color == 1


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
    assert L.plan(s, True, L.NIGHT, 9) == [L.ON]


def test_night_light_after_restart():
    s = L.LampState()
    L.apply(s, L.NIGHT_LIGHT)
    assert s.on and s.on_uncertain and s.brightness == L.NIGHT and not s.brightness_uncertain
    p = L.plan(s, True, 6, 5)
    assert p[:2] == [L.ON, L.BRIGHTER] and p.count(L.BRIGHTER) == 6 and p.count(L.DIMMER) == 0


def test_in_sync_after_hearing():
    s = known(True, 5, 5)
    L.apply(s, L.DIMMER)
    assert L.plan(s, True, 4, 5) == [L.ON]


def test_plain_on_leaves_uncertain_axes_alone():
    s = L.LampState()
    assert L.plan(s, True) == [L.ON]
    assert s.brightness_uncertain and s.color_uncertain
    assert L.DIMMER not in L.plan(s, True, None, 3) and s.brightness_uncertain  # colour only


def test_colour_only_in_night_light_stays_in_night_light():
    s = known(True, L.NIGHT, 1)
    assert L.plan(s, True, None, 9) == [L.ON] and s.brightness == L.NIGHT


def test_timer_makes_on_off_uncertain():
    s = known(True, 5, 5)
    L.apply(s, L.TIMER)
    assert L.plan(s, True, 5, 5) == [L.ON]
    assert s.on and not s.on_uncertain


def test_off_from_night_light_then_on():
    s = known(True, L.NIGHT, 1)
    assert L.plan(s, False) == [L.OFF] and s.brightness_uncertain
    p = L.plan(s, True, 4, None)
    assert p[:2] == [L.ON, L.BRIGHTER] and p.count(L.DIMMER) == L.BRIGHTNESS_STEPS - 1 + L.MARGIN
    assert (s.brightness, s.brightness_uncertain) == (4, False)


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
