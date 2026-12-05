"""Per-room enable switch."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import ClimateGovernorConfigEntry
from .const import DOMAIN
from .entity import RoomEntity
from .runtime import RoomRunner, SolarHub


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ClimateGovernorConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add a switch for every room, and the away switch for the hub."""
    for subentry_id, runner in entry.runtime_data.rooms.items():
        async_add_entities([RoomEnabledSwitch(runner)], config_subentry_id=subentry_id)
    async_add_entities([AwayModeSwitch(entry.runtime_data.hub)])


class AwayModeSwitch(RestoreEntity, SwitchEntity):
    """While on, every room runs only its solar profile."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "away_mode"

    def __init__(self, hub: SolarHub) -> None:
        self._hub = hub
        self._attr_unique_id = f"{hub.entry_id}_away_mode"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.entry_id)},
            name="Climate Governor",
            manufacturer="Climate Governor",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Restore the last known state and follow hub changes."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        # Rooms have not started yet, so setting the flag directly is enough.
        self._hub.away = last is not None and last.state == STATE_ON
        self.async_on_remove(self._hub.add_listener(self.async_write_ha_state))

    @property
    def is_on(self) -> bool:
        """Return True while away mode is on."""
        return self._hub.away

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn away mode on."""
        await self._hub.async_set_away(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn away mode off."""
        await self._hub.async_set_away(False)


class RoomEnabledSwitch(RoomEntity, SwitchEntity):
    """Turns governing on or off for a room."""

    def __init__(self, runner: RoomRunner) -> None:
        super().__init__(runner, "enabled")

    async def async_added_to_hass(self) -> None:
        """Restore the last known state."""
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        self._runner.restore_enabled(last is None or last.state != STATE_OFF)

    @property
    def is_on(self) -> bool:
        """Return True if the room is being governed."""
        return self._runner.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the room."""
        await self._runner.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the room."""
        await self._runner.async_set_enabled(False)
