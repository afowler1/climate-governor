# Climate Governor

Set-and-forget thermostat bands for split-system air conditioners in Home Assistant.

Each room's profiles have a cool trigger and a heat trigger. The governor leaves the unit alone while the room stays between them, switches it on when the room crosses one, and switches it off again once the room is back by the profile's swing. Each side can be raised or lowered on its own, from a dashboard, without touching the other side or the other profile.

## Install

1. In HACS, add this repository as a custom repository (category: Integration).
2. Install **Climate Governor** and restart Home Assistant.
3. Add the **Climate Governor** integration from Settings > Devices & services.

Requires Home Assistant 2025.3 or newer.

## Setup

**Hub.** Optionally choose a grid export power sensor (positive while exporting). Without one, solar profiles never run. The reserve is the amount of export to leave unused, and the averaging window smooths cloud flicker.

**Rooms.** Use *Add room* on the integration. Each room has:

- A climate entity, and optionally a temperature sensor (otherwise the unit's own reading is used; it is also used whenever the sensor is unavailable or older than the age limit) and a sleep timer that pauses control while active.
- Allowed modes, fan mode, setpoint limits, minimum run and off times, and an optional sensor age limit.
- An overnight profile and a solar profile.

Setpoints are rounded to the unit's step and clamped to both your limits and the limits the climate entity reports.

## Profiles

A profile is active when its time window is open (windows may cross midnight). Each profile has:

| Setting | Meaning |
| --- | --- |
| Cool when at or above | Start cooling once the room reaches this |
| Heat when at or below | Start heating once the room falls to this |
| Swing | Stop once the room is this far back past the trigger (cool stops at `cool trigger - swing`, heat at `heat trigger + swing`) |
| Push | Command the unit this far beyond the stop point (negative for a gentler setpoint) |

When a profile can both heat and cool, the triggers must be at least 2° apart, and each stop point is kept at least 1° short of the other side's trigger so the unit never stops where the opposite mode would start.

The triggers are also `number` entities (for example `number.office_night_cool_above`), so they can be changed from a dashboard. A change applies immediately without reloading, and is saved to the room's settings, so the config flow always shows the same values.

Profiles are checked in order, overnight first, and the first open one applies. When no profile is open, a unit the governor could be controlling is switched off. Units in other modes (dry, fan only) are left alone.

## Solar

A solar profile only runs while there is spare export. Each room declares an estimated power draw and a priority. The governor averages the export sensor, subtracts the reserve, and hands the budget to rooms in priority order (lowest number first). Rooms already running on solar count against the budget, and a room that no longer fits stops after its minimum run time.

## Entities

Each room gets a device with:

- `switch` Enabled: turn governing on or off for the room.
- `number` Night/Solar cool above and heat below: one per side a profile can run (a side whose mode is not allowed gets no entity).
- `sensor` Status: `disabled`, `sleep`, `idle`, `heating`, `cooling` or `waiting`, with `reason`, `profile`, `last_error`, `export_w`, `away_mode` and `temperature_source` (`sensor` or `unit`) attributes.

The hub device has the solar export, budget and in-use sensors, and:

- `switch` Away mode: while on, every room runs only its solar profile. Overnight profiles are skipped, and a unit the governor started overnight is switched off. The state survives restarts.

## Development

```
pip install -r requirements_test.txt
pytest
```

The decision logic lives in `controller.py` and `solar.py` with no Home Assistant imports, so it is tested directly. `runtime.py` connects it to Home Assistant.
