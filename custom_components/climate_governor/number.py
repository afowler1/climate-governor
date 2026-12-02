"""Per-profile heat and cool triggers."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ClimateGovernorConfigEntry
from .const import (
    CONF_COOL_ABOVE,
    CONF_HEAT_BELOW,
    DOMAIN,
    THRESHOLD_MAX,
    THRESHOLD_MIN,
    THRESHOLD_STEP,
)
from .controller import cools, heats
from .entity import RoomEntity
from .runtime import RoomRunner


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClimateGovernorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a number for each side a room's profiles can run."""
    wanted: set[str] = set()
    for subentry_id, runner in entry.runtime_data.rooms.items():
        entities = []
        settings = runner.settings
        for profile in settings.profiles:
            if cools(settings, profile):
                entities.append(ThresholdNumber(runner, profile.name, CONF_COOL_ABOVE))
            if heats(settings, profile):
                entities.append(ThresholdNumber(runner, profile.name, CONF_HEAT_BELOW))
        wanted.update(e.unique_id for e in entities)
        async_add_entities(entities, config_subentry_id=subentry_id)

    # Drop numbers for sides that were switched off in a room's settings
    registry = er.async_get(hass)
    for reg in er.async_entries_for_config_entry(registry, entry.entry_id):
        if reg.domain == "number" and reg.platform == DOMAIN and reg.unique_id not in wanted:
            registry.async_remove(reg.entity_id)


class ThresholdNumber(RoomEntity, NumberEntity):
    """Where one side of a profile starts the unit."""

    _attr_device_class = NumberDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
    _attr_native_min_value = THRESHOLD_MIN
    _attr_native_max_value = THRESHOLD_MAX
    _attr_native_step = THRESHOLD_STEP
    _attr_mode = NumberMode.BOX

    def __init__(self, runner: RoomRunner, profile: str, side: str) -> None:
        super().__init__(runner, f"{profile}_{side}")
        self._profile = profile
        self._side = side
        self._attr_icon = "mdi:snowflake-thermometer" if side == CONF_COOL_ABOVE else "mdi:fire"

    @property
    def native_value(self) -> float | None:
        """Return the trigger."""
        return self._runner.threshold(self._profile, self._side)

    async def async_set_native_value(self, value: float) -> None:
        """Move the trigger."""
        await self._runner.async_set_threshold(self._profile, self._side, value)
