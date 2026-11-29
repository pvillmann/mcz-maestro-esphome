# MCZ Maestro – the MCZ app in Home Assistant

A Home Assistant integration that brings **every function of the MCZ Maestro app** to Home
Assistant, including the technician menu (116 parameters), recipes, chrono week program,
brazier cleaning, component test, alarm history and a raw terminal. It comes with a panel in
the sidebar that looks and works like the app.

It needs an ESP with the `mcz_maestro` ESPHome component of this repository on the stove's
cloud module slot. The ESP takes the place of the cloud module: Home Assistant sends the same
commands the app sends, the ESP passes them to the mainboard and reports every reply.

```
Home Assistant ──action mcz_command──▶ ESP (J5) ──C|...^──▶ mainboard
       ▲                                  │
       └──────event esphome.mcz_frame─────┘
```

## 1. ESP configuration

Add to the ESPHome configuration of the stove (component version with the bridge):

```yaml
api:
  homeassistant_services: true      # lets the ESP fire esphome.mcz_frame
  actions:
    - action: mcz_command
      variables:
        command: string
      then:
        - mcz_maestro.send_command: !lambda 'return command;'
    - action: mcz_technician
      variables:
        state: bool
      then:
        - mcz_maestro.technician_mode: !lambda 'return state;'

mcz_maestro:
  # ... your options ...
  technician_timeout: 15min
  on_frame:
    - homeassistant.event:
        event: esphome.mcz_frame
        data:
          frame: !lambda 'return frame;'
          command: !lambda 'return command;'

text_sensor:
  - platform: mcz_maestro
    brazier: { name: "Brennschale" }

button:
  - platform: mcz_maestro
    brazier_cleaning: { name: "Brennschale reinigen" }

switch:
  - platform: mcz_maestro
    technician_mode: { name: "Techniker-Modus" }
```

The bridge checks every command (see [docs/app-protocol.md](../docs/app-protocol.md#protection-in-the-bridge)):
database writes outside the user cells, the component test, the factory reset / database selection,
the baud rate and the boot mode are only passed in technician mode.

## 2. Integration

1. Copy `custom_components/mcz_maestro` to `/config/custom_components/`.
2. Restart Home Assistant, then *Settings → Devices & services → Add integration → MCZ Maestro*.
3. Pick the ESPHome device. The technician PIN defaults to **0434** like the app; change it in the
   options.

The panel **MCZ Maestro** appears in the sidebar.

## What you get

- **Panel**: home with state, temperatures and setpoints; fans; basic settings, functions and
  settings menus of the app; technician menu behind the PIN with a countdown; parameter pages;
  a chrono week painter (OFF/T1/T2/T3, 48 half hours per day); animated brazier cleaning; alarm
  history; versions; info table; raw terminal with the last frames.
- **Entities**: 89 numbers (technician parameters, `config` category), 27 read-only parameter
  sensors (times page), alarm history, chrono program per day, database name/revision, serial
  number, last frame, technician mode switch, database select, "read everything" button. The
  basic functions are native ESP entities (automations keep working without the integration).
- **Services**: `mcz_maestro.write_parameter`, `write_database`, `write_page_field`,
  `set_chrono_day`, `refresh`, `unlock_technician`, `lock_technician`, `send_command` (returns the
  reply).

## Safety

A pellet stove is a combustion appliance. The technician pages change the calibration of the
mainboard: write down the old value before changing it. The component test drives fans, auger,
igniter and pump directly: only with the stove off and cold, and stay in front of it. Selecting a
database sends the same command as the factory reset.

## Development without a stove

`dev/custom_components/mcz_sim` simulates a stove behind an ESP: it offers
`esphome.mcz_sim_mcz_command`, answers every read with realistic frames (the information frame of
a real hydro board), applies writes, plays the brazier cleaning and refuses protected commands
without technician mode. Add `mcz_sim:` to `configuration.yaml`, then set up MCZ Maestro with the
node `mcz_sim`.

Tests of the protocol module: `python3 -m pytest homeassistant/tests`.
