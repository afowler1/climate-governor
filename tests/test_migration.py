"""Tests for upgrading stored room settings."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from custom_components.climate_governor.controller import (
    ActionKind,
    HvacMode,
    Inputs,
    decide,
)
from custom_components.climate_governor.migration import migrate_room_v1_2
from custom_components.climate_governor.runtime import build_settings

TZ = timezone(timedelta(hours=10))

# The Master Bedroom as it was stored before per-side thresholds
BEDROOM_V1 = {
    "allow_cool": True,
    "allow_heat": True,
    "climate_entity": "climate.aircon1",
    "default_target": 26.0,
    "overnight_allow_heat": False,
    "overnight_enabled": True,
    "overnight_overdrive": 0.0,
    "overnight_start_margin": 3.0,
    "overnight_stop_margin": -2.0,
    "overnight_window_end": "06:00:00",
    "overnight_window_start": "21:00:00",
    "solar_allow_heat": False,
    "solar_enabled": True,
    "solar_overdrive": 0.0,
    "solar_start_margin": 1.0,
    "solar_stop_margin": 0.5,
    "solar_target_offset": -3.0,
    "solar_window_end": "17:00:00",
    "solar_window_start": "06:00:00",
}


def test_thresholds_come_from_the_live_target() -> None:
    new = migrate_room_v1_2(BEDROOM_V1, 24.0)
    assert new["overnight_cool_above"] == 27
    assert new["overnight_heat_below"] == 21
    assert new["overnight_swing"] == 1
    assert new["overnight_push"] == 2
    assert new["solar_cool_above"] == 22
    assert new["solar_heat_below"] == 20
    assert new["solar_swing"] == 1.5
    assert new["solar_push"] == -0.5
    for key in ("default_target", "overnight_start_margin", "solar_target_offset", "solar_overdrive"):
        assert key not in new
    assert new["climate_entity"] == "climate.aircon1"


def test_falls_back_to_the_starting_target() -> None:
    assert migrate_room_v1_2(BEDROOM_V1, None)["overnight_cool_above"] == 29


def _legacy_decide(data: dict, target: float, hour: int, current: float, mode: str):
    """The old symmetric-band rules, for comparison."""
    profile = "overnight" if hour >= 21 or hour < 6 else "solar"
    start = data[f"{profile}_start_margin"]
    stop = data[f"{profile}_stop_margin"]
    centre = target + data.get(f"{profile}_target_offset", 0.0)
    if mode == "cool":
        return "stop" if current <= centre - stop else "none"
    if current >= centre + start:
        return ("start", centre - data[f"{profile}_overdrive"])
    return "none"


@pytest.mark.parametrize("hour", [12, 23])
@pytest.mark.parametrize("mode", ["off", "cool"])
def test_behaves_exactly_as_before(hour: int, mode: str) -> None:
    target = 24.0
    settings = build_settings(migrate_room_v1_2(BEDROOM_V1, target))
    for tenth in range(150, 350):
        current = tenth / 10
        decision = decide(
            settings,
            Inputs(
                now=datetime(2026, 12, 2, hour, tzinfo=TZ),
                current=current,
                unit_mode=mode,
                solar_ok=True,
            ),
        )
        expected = _legacy_decide(BEDROOM_V1, target, hour, current, mode)
        if expected == "stop":
            assert decision.kind is ActionKind.STOP, current
        elif expected == "none":
            assert decision.kind is ActionKind.NONE, current
        else:
            assert decision.kind is ActionKind.START, current
            assert decision.mode is HvacMode.COOL
            assert decision.setpoint == round(expected[1]), current
