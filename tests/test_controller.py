"""Tests for the pure controller logic."""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

from custom_components.climate_governor.controller import (
    ActionKind,
    HvacMode,
    Inputs,
    Profile,
    RoomSettings,
    band,
    decide,
    in_window,
    snap,
    solar_only,
    stop_points,
)

TZ = timezone(timedelta(hours=10))


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 5, hour, minute, tzinfo=TZ)


# Heat at 21 or below, cool at 31 or above, run back to 26, push 2 past it
NIGHT = Profile(
    name="overnight",
    cool_above=31,
    heat_below=21,
    swing=5,
    push=2,
    window_start=time(21, 0),
    window_end=time(6, 0),
)
# Cool at 26 or above until 24.5, setpoint half a degree gentler (25)
SOLAR = Profile(
    name="solar",
    cool_above=26,
    heat_below=24,
    swing=1.5,
    push=-0.5,
    window_start=time(9, 0),
    window_end=time(16, 0),
    requires_solar=True,
    allow_heat=False,
)


def settings(*profiles: Profile, **kwargs) -> RoomSettings:
    return RoomSettings(profiles=profiles or (NIGHT,), **kwargs)


def inputs(hour: int = 23, current: float | None = 26, **kwargs) -> Inputs:
    base = {"now": at(hour), "current": current, "unit_mode": "off"}
    base.update(kwargs)
    return Inputs(**base)


def test_window_wraps_midnight() -> None:
    assert in_window(time(23, 0), time(21, 0), time(6, 0))
    assert in_window(time(2, 0), time(21, 0), time(6, 0))
    assert not in_window(time(12, 0), time(21, 0), time(6, 0))
    assert not in_window(time(6, 0), time(21, 0), time(6, 0))


def test_window_without_bounds_is_always_open() -> None:
    assert in_window(time(12, 0), None, None)


def test_snap_rounds_and_clamps() -> None:
    assert snap(24.4, 1, 18, 27) == 24
    assert snap(28, 1, 18, 27) == 27
    assert snap(10, 1, 18, 27) == 18
    assert snap(24.3, 0.5, 18, 27) == 24.5


def test_in_band_does_nothing() -> None:
    decision = decide(settings(), inputs(current=28))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "in_band"


def test_cool_starts_with_overdrive() -> None:
    decision = decide(settings(), inputs(current=31))
    assert decision.kind is ActionKind.START
    assert decision.mode is HvacMode.COOL
    assert decision.setpoint == 24


def test_heat_setpoint_is_clamped_to_unit_maximum() -> None:
    decision = decide(settings(), inputs(current=21))
    assert decision.mode is HvacMode.HEAT
    assert decision.setpoint == 27


def test_setpoint_above_unit_maximum_is_clamped() -> None:
    night = Profile(
        name="overnight",
        cool_above=37,
        heat_below=21,
        swing=3,
        window_start=time(21, 0),
        window_end=time(6, 0),
    )
    decision = decide(settings(night), inputs(current=37))
    assert decision.mode is HvacMode.COOL
    assert decision.setpoint == 27


def test_respects_allowed_modes() -> None:
    assert decide(settings(allow_heat=False), inputs(current=20)).kind is ActionKind.NONE
    assert decide(settings(allow_cool=False), inputs(current=32)).kind is ActionKind.NONE


def test_profile_can_forbid_heating() -> None:
    cool_only = Profile(name="solar", cool_above=28, heat_below=24, swing=2, allow_heat=False)
    assert decide(settings(cool_only), inputs(current=20)).kind is ActionKind.NONE
    assert decide(settings(cool_only), inputs(current=32)).mode is HvacMode.COOL


def test_heating_stops_at_target() -> None:
    running = inputs(current=26, unit_mode="heat")
    assert decide(settings(), running).kind is ActionKind.STOP
    assert decide(settings(), inputs(current=25, unit_mode="heat")).reason == "heating"


def test_cooling_stops_at_target() -> None:
    assert decide(settings(), inputs(current=26, unit_mode="cool")).kind is ActionKind.STOP
    assert decide(settings(), inputs(current=27, unit_mode="cool")).reason == "cooling"


def test_stops_when_window_ends() -> None:
    decision = decide(settings(), inputs(hour=7, unit_mode="cool", owned=True))
    assert decision.kind is ActionKind.STOP
    assert decision.reason == "outside_profiles"


def test_manual_run_outside_window_is_left_alone() -> None:
    decision = decide(settings(), inputs(hour=14, unit_mode="cool", owned=False))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "outside_profiles"


def test_leaves_unit_alone_outside_window_if_configured() -> None:
    decision = decide(settings(stop_when_idle=False), inputs(hour=7, unit_mode="cool", owned=True))
    assert decision.kind is ActionKind.NONE


def test_idle_outside_window_does_nothing() -> None:
    assert decide(settings(), inputs(hour=12, current=35)).kind is ActionKind.NONE


def test_sleep_timer_pauses_control() -> None:
    decision = decide(settings(), inputs(current=35, sleep_active=True))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "sleep_timer"


def test_missing_temperature_does_nothing() -> None:
    decision = decide(settings(), inputs(current=None))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "no_temperature"


def test_unavailable_unit_does_nothing() -> None:
    assert decide(settings(), inputs(current=35, unit_mode="unavailable")).kind is ActionKind.NONE


def test_other_modes_are_left_alone() -> None:
    decision = decide(settings(), inputs(current=35, unit_mode="dry"))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "unit_in_other_mode"


def test_min_on_defers_stop() -> None:
    recent = at(22, 58)
    decision = decide(settings(), inputs(current=26, unit_mode="cool", last_change=recent))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "min_on"


def test_min_off_defers_start() -> None:
    recent = at(22, 58)
    decision = decide(settings(), inputs(current=31, last_change=recent))
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "min_off"


def test_solar_profile_needs_solar_gate() -> None:
    cfg = settings(NIGHT, SOLAR)
    closed = decide(cfg, inputs(hour=12, current=28, solar_ok=False))
    assert closed.kind is ActionKind.NONE
    assert closed.profile is None
    opened = decide(cfg, inputs(hour=12, current=28, solar_ok=True))
    assert opened.kind is ActionKind.START
    assert opened.profile == "solar"
    # cooling starts at 26, stops at 24.5, setpoint 24.5 + 0.5 = 25
    assert opened.setpoint == 25


def test_solar_stops_when_gate_closes() -> None:
    cfg = settings(NIGHT, SOLAR)
    decision = decide(cfg, inputs(hour=12, current=25, unit_mode="cool", solar_ok=False, owned=True))
    assert decision.kind is ActionKind.STOP


def test_first_open_profile_wins() -> None:
    always = Profile(name="a", cool_above=27, heat_below=25)
    other = Profile(name="b", cool_above=35, heat_below=17)
    decision = decide(settings(always, other), inputs(current=28))
    assert decision.profile == "a"


def test_fan_mode_is_passed_through() -> None:
    decision = decide(settings(fan_mode="low"), inputs(current=31))
    assert decision.fan_mode == "low"


def test_moving_one_side_leaves_the_other_alone() -> None:
    warmer = Profile(name="overnight", cool_above=33, heat_below=21, swing=5, push=2)
    # Cooling now waits until 33 ...
    assert decide(settings(warmer), inputs(current=31)).reason == "in_band"
    assert decide(settings(warmer), inputs(current=33)).mode is HvacMode.COOL
    # ... and stops at 28, while heating still starts at 21 and stops at 26
    assert decide(settings(warmer), inputs(current=28, unit_mode="cool")).kind is ActionKind.STOP
    assert decide(settings(warmer), inputs(current=21)).mode is HvacMode.HEAT
    assert decide(settings(warmer), inputs(current=26, unit_mode="heat")).kind is ActionKind.STOP
    assert decide(settings(warmer), inputs(current=25.5, unit_mode="heat")).reason == "heating"


def test_stop_points_keep_clear_of_the_other_trigger() -> None:
    wide_swing = Profile(name="p", cool_above=26, heat_below=22, swing=6)
    stop_cool, stop_heat = stop_points(settings(wide_swing), wide_swing)
    assert stop_cool == 23
    assert stop_heat == 25


def test_stop_points_unclamped_for_a_side_that_never_runs() -> None:
    cool_only = Profile(name="p", cool_above=26, heat_below=22, swing=6, allow_heat=False)
    assert stop_points(settings(cool_only), cool_only)[0] == 20


def test_band_hides_sides_that_never_run() -> None:
    points = band(settings(), SOLAR)
    assert points["cool_above"] == 26
    assert points["stop_cool_at"] == 24.5
    assert points["heat_below"] is None
    assert points["stop_heat_at"] is None


def test_away_mode_keeps_only_solar_profiles() -> None:
    away = solar_only(settings(NIGHT, SOLAR))
    assert [p.name for p in away.profiles] == ["solar"]


def test_away_mode_skips_overnight_cooling() -> None:
    hot_night = inputs(hour=23, current=33)
    assert decide(settings(NIGHT, SOLAR), hot_night).kind is ActionKind.START
    decision = decide(solar_only(settings(NIGHT, SOLAR)), hot_night)
    assert decision.kind is ActionKind.NONE
    assert decision.reason == "outside_profiles"


def test_away_mode_stops_an_owned_overnight_run() -> None:
    decision = decide(
        solar_only(settings(NIGHT, SOLAR)), inputs(hour=23, unit_mode="cool", owned=True)
    )
    assert decision.kind is ActionKind.STOP


def test_away_mode_still_cools_on_solar() -> None:
    decision = decide(solar_only(settings(NIGHT, SOLAR)), inputs(hour=12, current=28, solar_ok=True))
    assert decision.kind is ActionKind.START
    assert decision.mode is HvacMode.COOL
