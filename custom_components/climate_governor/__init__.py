"""Climate Governor: set-and-forget thermostat bands for split systems."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.restore_state import async_get as async_get_restore_state
from homeassistant.helpers.start import async_at_started

from .const import DOMAIN, LIVE_KEYS, PLATFORMS, SUBENTRY_ROOM
from .migration import migrate_room_v1_2
from .runtime import RoomRunner, SolarHub, async_remove_store

_LOGGER = logging.getLogger(__name__)


@dataclass
class GovernorData:
    """Objects shared by the platforms."""

    hub: SolarHub
    rooms: dict[str, RoomRunner]
    # Everything except the live thresholds, to tell a dashboard tweak
    # (applied in place) from a settings change (needs a reload).
    structure: Any = field(default=None)


type ClimateGovernorConfigEntry = ConfigEntry[GovernorData]


def _structure(entry: ConfigEntry) -> Any:
    return (
        dict(entry.data),
        {
            subentry_id: (
                subentry.subentry_type,
                subentry.title,
                {k: v for k, v in subentry.data.items() if k not in LIVE_KEYS},
            )
            for subentry_id, subentry in entry.subentries.items()
        },
    )


async def async_setup_entry(hass: HomeAssistant, entry: ClimateGovernorConfigEntry) -> bool:
    """Set up the hub and a runner per room."""
    hub = SolarHub(hass, entry)
    await hub.async_load()
    rooms = {
        subentry_id: RoomRunner(hass, hub, entry, subentry)
        for subentry_id, subentry in entry.subentries.items()
        if subentry.subentry_type == SUBENTRY_ROOM
    }
    hub.rooms = rooms
    entry.runtime_data = GovernorData(hub=hub, rooms=rooms, structure=_structure(entry))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    await hub.async_start()

    async def _async_start_rooms(_: HomeAssistant) -> None:
        for runner in rooms.values():
            await runner.async_start()

    # Wait until Home Assistant has fully started, so the climate entities
    # and sensors have loaded before any room acts on them.
    entry.async_on_unload(async_at_started(hass, _async_start_rooms))
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ClimateGovernorConfigEntry) -> bool:
    """Stop the runners and unload the platforms."""
    data = entry.runtime_data
    for runner in data.rooms.values():
        runner.async_stop()
    data.hub.async_stop()
    await data.hub.async_save()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ClimateGovernorConfigEntry) -> None:
    """Delete the saved room state."""
    await async_remove_store(hass, entry.entry_id)


async def _async_update_listener(hass: HomeAssistant, entry: ClimateGovernorConfigEntry) -> None:
    """Apply threshold tweaks in place; reload for anything else."""
    data = entry.runtime_data
    if _structure(entry) == data.structure:
        for subentry_id, runner in data.rooms.items():
            runner.apply_live(entry.subentries[subentry_id].data)
        return
    await hass.config_entries.async_reload(entry.entry_id)


def _legacy_target(hass: HomeAssistant, subentry_id: str) -> float | None:
    """Return the value the room's old target number was last set to."""
    entity_id = er.async_get(hass).async_get_entity_id(
        "number", DOMAIN, f"{subentry_id}_target"
    )
    if entity_id is None:
        return None
    state = hass.states.get(entity_id)
    if state is None:
        stored = async_get_restore_state(hass).async_get_stored_state(entity_id)
        state = stored.state if stored else None
    try:
        return float(state.state) if state else None
    except ValueError:
        return None


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Upgrade stored settings."""
    if entry.version > 1:
        return False
    if entry.minor_version < 2:
        registry = er.async_get(hass)
        for subentry_id, subentry in entry.subentries.items():
            if subentry.subentry_type != SUBENTRY_ROOM:
                continue
            target = _legacy_target(hass, subentry_id)
            new = migrate_room_v1_2(subentry.data, target)
            hass.config_entries.async_update_subentry(entry, subentry, data=new)
            _LOGGER.info(
                "%s: moved to per-side thresholds from target %s", subentry.title, target
            )
            # The target number is replaced by per-profile thresholds
            if entity_id := registry.async_get_entity_id(
                "number", DOMAIN, f"{subentry_id}_target"
            ):
                registry.async_remove(entity_id)
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True
