"""Pure helpers for upgrading stored room settings.

No Home Assistant imports, so these are unit tested directly.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .const import (
    CONF_COOL_ABOVE,
    CONF_HEAT_BELOW,
    CONF_PUSH,
    CONF_SWING,
    LEGACY_DEFAULT_TARGET,
    LEGACY_OVERDRIVE,
    LEGACY_START_MARGIN,
    LEGACY_STOP_MARGIN,
    LEGACY_TARGET_OFFSET,
    PROFILES,
)

LEGACY_DEFAULT = 26.0


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def migrate_room_v1_2(data: Mapping[str, Any], target: float | None) -> dict[str, Any]:
    """Turn a target with symmetric margins into per-side thresholds.

    `target` is the room's target number as it was last set; when unknown the
    room's starting target is used. The result behaves exactly as before:

    - cooling starts at target + offset + start margin (heating mirrors it),
    - it stops start + stop margin back past that trigger (the swing),
    - the unit is commanded overdrive - stop margin beyond the stop point.
    """
    new = dict(data)
    if target is None:
        target = _number(data.get(LEGACY_DEFAULT_TARGET), LEGACY_DEFAULT)
    for profile in PROFILES:

        def legacy(field: str, default: float) -> float:
            return _number(new.pop(f"{profile}_{field}", None), default)

        start = legacy(LEGACY_START_MARGIN, 2.0)
        stop = legacy(LEGACY_STOP_MARGIN, 0.0)
        overdrive = legacy(LEGACY_OVERDRIVE, 0.0)
        centre = target + legacy(LEGACY_TARGET_OFFSET, 0.0)
        new[f"{profile}_{CONF_COOL_ABOVE}"] = centre + start
        new[f"{profile}_{CONF_HEAT_BELOW}"] = centre - start
        new[f"{profile}_{CONF_SWING}"] = max(0.0, start + stop)
        new[f"{profile}_{CONF_PUSH}"] = overdrive - stop
    new.pop(LEGACY_DEFAULT_TARGET, None)
    return new
