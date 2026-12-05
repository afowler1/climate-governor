"""Pure decision logic for a single room.

Nothing in here touches Home Assistant, so it can be unit tested directly.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum

UNAVAILABLE_STATES = ("unavailable", "unknown")

# Decision reasons (also surfaced on the status sensor)
R_SLEEP = "sleep_timer"
R_UNIT_UNAVAILABLE = "unit_unavailable"
R_NO_TEMPERATURE = "no_temperature"
R_OUTSIDE = "outside_profiles"
R_IN_BAND = "in_band"
R_HEATING = "heating"
R_COOLING = "cooling"
R_TARGET_REACHED = "target_reached"
R_MIN_ON = "min_on"
R_MIN_OFF = "min_off"
R_STARTED_HEAT = "started_heat"
R_STARTED_COOL = "started_cool"
R_OTHER_MODE = "unit_in_other_mode"


class HvacMode(StrEnum):
    """Modes the governor will command."""

    OFF = "off"
    HEAT = "heat"
    COOL = "cool"


class ActionKind(StrEnum):
    """What the caller should do."""

    NONE = "none"
    STOP = "stop"
    START = "start"


def in_window(now: time, start: time | None, end: time | None) -> bool:
    """Return True if `now` is inside the window. Windows may wrap midnight."""
    if start is None or end is None or start == end:
        return True
    if start < end:
        return start <= now < end
    return now >= start or now < end


# Keep a stop point at least this far from the opposite side's trigger, so
# cooling never stops where heating would start (and vice versa).
MIN_STOP_GAP = 1.0
# The smallest gap allowed between the heat and cool triggers of a profile.
MIN_SIDE_GAP = 2.0


@dataclass(frozen=True, slots=True)
class Profile:
    """A band of behaviour that is active when its gate is open.

    Each side has its own trigger: cooling starts at `cool_above` or warmer,
    heating at `heat_below` or cooler. Once running, the unit stops after the
    room has moved `swing` degrees back past the trigger, and is commanded to
    `push` degrees beyond that stop point.
    """

    name: str
    cool_above: float
    heat_below: float
    swing: float = 1.0
    push: float = 0.0
    window_start: time | None = None
    window_end: time | None = None
    requires_solar: bool = False
    allow_heat: bool = True
    allow_cool: bool = True

    def gate_open(self, now: time, solar_ok: bool) -> bool:
        """Return True if this profile applies right now."""
        if self.requires_solar and not solar_ok:
            return False
        return in_window(now, self.window_start, self.window_end)


@dataclass(frozen=True, slots=True)
class RoomSettings:
    """Static behaviour for a room. Profiles are in priority order."""

    profiles: tuple[Profile, ...]
    allow_heat: bool = True
    allow_cool: bool = True
    min_set: float = 18.0
    max_set: float = 27.0
    step: float = 1.0
    fan_mode: str | None = None
    min_on: timedelta = timedelta(minutes=5)
    min_off: timedelta = timedelta(minutes=5)
    stop_when_idle: bool = True


@dataclass(frozen=True, slots=True)
class Inputs:
    """A snapshot of the world for one evaluation."""

    now: datetime
    current: float | None
    unit_mode: str
    solar_ok: bool = False
    sleep_active: bool = False
    last_change: datetime | None = None
    owned: bool = False


@dataclass(frozen=True, slots=True)
class Decision:
    """The result of one evaluation."""

    kind: ActionKind
    reason: str
    profile: str | None = None
    mode: HvacMode | None = None
    setpoint: float | None = None
    fan_mode: str | None = None


def active_profile(settings: RoomSettings, now: time, solar_ok: bool) -> Profile | None:
    """Return the first profile whose gate is open."""
    for profile in settings.profiles:
        if profile.gate_open(now, solar_ok):
            return profile
    return None


def solar_only(settings: RoomSettings) -> RoomSettings:
    """Drop every profile that does not run on excess solar (used in away mode)."""
    return dataclasses.replace(
        settings, profiles=tuple(p for p in settings.profiles if p.requires_solar)
    )


def snap(value: float, step: float, low: float, high: float) -> float:
    """Round to the unit's step, then clamp to its range."""
    if step > 0:
        value = round(value / step) * step
    return max(low, min(high, value))


def _elapsed(since: datetime | None, now: datetime, needed: timedelta) -> bool:
    """Return True if at least `needed` has passed since `since`."""
    return since is None or now - since >= needed


def _stop(settings: RoomSettings, inputs: Inputs, reason: str, profile: str | None) -> Decision:
    if not _elapsed(inputs.last_change, inputs.now, settings.min_on):
        return Decision(ActionKind.NONE, R_MIN_ON, profile)
    return Decision(ActionKind.STOP, reason, profile, HvacMode.OFF)


def cools(settings: RoomSettings, profile: Profile) -> bool:
    """Return True if the profile may cool."""
    return settings.allow_cool and profile.allow_cool


def heats(settings: RoomSettings, profile: Profile) -> bool:
    """Return True if the profile may heat."""
    return settings.allow_heat and profile.allow_heat


def stop_points(settings: RoomSettings, profile: Profile) -> tuple[float, float]:
    """Return where cooling and heating stop, as (stop_cool_at, stop_heat_at)."""
    stop_cool = profile.cool_above - profile.swing
    stop_heat = profile.heat_below + profile.swing
    if cools(settings, profile) and heats(settings, profile):
        stop_cool = max(stop_cool, profile.heat_below + MIN_STOP_GAP)
        stop_heat = min(stop_heat, profile.cool_above - MIN_STOP_GAP)
    return stop_cool, stop_heat


def _start(
    settings: RoomSettings, inputs: Inputs, profile: Profile, mode: HvacMode
) -> Decision:
    if not _elapsed(inputs.last_change, inputs.now, settings.min_off):
        return Decision(ActionKind.NONE, R_MIN_OFF, profile.name)
    stop_cool, stop_heat = stop_points(settings, profile)
    if mode is HvacMode.HEAT:
        raw = stop_heat + profile.push
        reason = R_STARTED_HEAT
    else:
        raw = stop_cool - profile.push
        reason = R_STARTED_COOL
    setpoint = snap(raw, settings.step, settings.min_set, settings.max_set)
    return Decision(
        ActionKind.START, reason, profile.name, mode, setpoint, settings.fan_mode
    )


def decide(settings: RoomSettings, inputs: Inputs) -> Decision:
    """Work out what to do with the unit."""
    if inputs.sleep_active:
        return Decision(ActionKind.NONE, R_SLEEP)
    if inputs.unit_mode in UNAVAILABLE_STATES:
        return Decision(ActionKind.NONE, R_UNIT_UNAVAILABLE)

    running = inputs.unit_mode in (HvacMode.HEAT, HvacMode.COOL)
    profile = active_profile(settings, inputs.now.time(), inputs.solar_ok)

    if profile is None:
        if running and settings.stop_when_idle and inputs.owned:
            return _stop(settings, inputs, R_OUTSIDE, None)
        return Decision(ActionKind.NONE, R_OUTSIDE)

    if inputs.current is None:
        return Decision(ActionKind.NONE, R_NO_TEMPERATURE, profile.name)

    current = inputs.current
    stop_cool, stop_heat = stop_points(settings, profile)

    if inputs.unit_mode == HvacMode.HEAT:
        if current >= stop_heat:
            return _stop(settings, inputs, R_TARGET_REACHED, profile.name)
        return Decision(ActionKind.NONE, R_HEATING, profile.name)

    if inputs.unit_mode == HvacMode.COOL:
        if current <= stop_cool:
            return _stop(settings, inputs, R_TARGET_REACHED, profile.name)
        return Decision(ActionKind.NONE, R_COOLING, profile.name)

    if inputs.unit_mode == HvacMode.OFF:
        if heats(settings, profile) and current <= profile.heat_below:
            return _start(settings, inputs, profile, HvacMode.HEAT)
        if cools(settings, profile) and current >= profile.cool_above:
            return _start(settings, inputs, profile, HvacMode.COOL)
        return Decision(ActionKind.NONE, R_IN_BAND, profile.name)

    return Decision(ActionKind.NONE, R_OTHER_MODE, profile.name)


def fmt(value: float) -> str:
    """Format a temperature without a trailing .0."""
    return f"{value:g}"


def band(settings: RoomSettings, profile: Profile) -> dict[str, float | None]:
    """Return the trigger and stop points for a profile (None for a side it never runs)."""
    stop_cool, stop_heat = stop_points(settings, profile)
    cool, heat = cools(settings, profile), heats(settings, profile)
    return {
        "heat_below": profile.heat_below if heat else None,
        "cool_above": profile.cool_above if cool else None,
        "stop_heat_at": stop_heat if heat else None,
        "stop_cool_at": stop_cool if cool else None,
    }


def band_summary(settings: RoomSettings, profile: Profile) -> str:
    """Return a short human description of when the unit will start."""
    parts = []
    if cools(settings, profile):
        parts.append(f"cool \u2265{fmt(profile.cool_above)}\u00b0")
    if heats(settings, profile):
        parts.append(f"heat \u2264{fmt(profile.heat_below)}\u00b0")
    return " \u00b7 ".join(parts)


def profile_window(profile: Profile) -> str:
    """Return a profile's window as text."""
    if profile.window_start is None or profile.window_end is None:
        return "all day"
    return f"{profile.window_start:%H:%M}\u2013{profile.window_end:%H:%M}"


def next_profile(settings: RoomSettings, now: time) -> tuple[Profile, time] | None:
    """Return the profile whose window opens soonest, and when."""
    best: tuple[float, Profile] | None = None
    for profile in settings.profiles:
        if profile.window_start is None:
            continue
        wait = (
            datetime.combine(date.min, profile.window_start)
            - datetime.combine(date.min, now)
        ).total_seconds() % 86400
        if best is None or wait < best[0]:
            best = (wait, profile)
    if best is None:
        return None
    return best[1], best[1].window_start
