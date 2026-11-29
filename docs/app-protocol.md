# Maestro protocol as used by the MCZ Maestro app

Reference for everything the official **MCZ Maestro** Android app (`it.fluidsoft.mcz.maestro`, by
Fluidsoft) sends to the stove, worked out from the app itself (29 Nov 2026) and checked against the
`mcz_maestro` component and a live M°HYDRO 1.44 board. It is the basis of the Home Assistant
bridge in [`homeassistant/`](../homeassistant/README.md).

Only interoperability facts are recorded here (commands, numbers, ranges). The app is not part of
this repository; `tools/gen_app_spec.py` extracts the parameter pages from a copy you obtained
yourself.

## Transport

The app has three transports with the same text protocol:

| Transport | How |
|---|---|
| Cloud | socket.io to the MCZ cloud: `chiedo {serialNumber, macAddress, tipoChiamata, richiesta}`; the cloud module (J5) forwards `richiesta` to the mainboard and answers with `rispondo {stringaRicevuta}` |
| Direct | WebSocket `ws://192.168.120.1:81/` on the stove's access point (local module J3) |
| USB serial | `C|<command>^` written to the mainboard's serial port, replies end with `^` |

The original cloud module firmware (Arduino ESP8266 core 2.3.0, Fluidsoft "MCZ - Remote Service")
is a pure pass-through. Its only own serial commands are `RecuperoSerialeIP^` and
`RispostaAccensioneRemoto|`. **The command vocabulary lives in the app**, not in the modules.
This is why an ESP on J5 can do everything the app can.

Frame format: command `C|<name>|<arg>...^`, reply `<type>|<field>|...^`, fields hexadecimal.
`P|PONG` / `PING|<version>` is the keep-alive of the direct link. `AA|...` acknowledges
`SalvaDataOra`.

## Reads

| Command | Reply type | Content |
|---|---|---|
| `RecuperoInfo` | `01` | live values (also the answer to every `WriteParametri`) |
| `RecuperoParametri` | `00` | one continuous hex string, one byte per value: limits and fitted options |
| `RecuperoParametriExtra|11` | `03` | recipes, inputs, eco stop, system temperatures |
| `RecuperoBancaDati|<page>` | `02` | one database page (2, 3, 4, 5, 6, 7, 8) |
| `RecuperoGiornoChrono` | `04` | chrono program of the 7 days, then T1, T2, T3 |
| `RecuperaAllarmi` | `0A` | alarm history: (state, unix time) pairs, `ffffffff` = empty |
| `RecuperoSondeWiFi` | `0B` | WiFi room probes: interval, summer interval, last seen, signal, offset |
| `RecuperoElencoBancheDati` | `0D` | selected database, then names (hex ASCII) |
| `RecuperoVersioneSW` | `0E` | serial number, firmware, database name/revision, access point name and **password** (field 5, masked by the bridge), module versions, baud rates |
| `RecuperoOreFunzionamento|8` | | hours are taken from the information frame instead |

### Information frame (type 01)

Field numbers are 1-based like the component (the app counts from 0). Temperatures are sent x 2,
255 = no probe.

| Field | Meaning | Field | Meaning |
|---|---|---|---|
| 1 | state (see `data/states.json`) | 31 | database number |
| 2-4 | front fan, ducted fan 1, ducted fan 2 | 32-36 | hour, minute, day, month, year |
| 5 | flue gas °C | 37 | total hours (seconds) |
| 6 | room (250 = thermostat input) | 38-42 | hours at power 1-5 (seconds) |
| 7, 8, 9 | puffer, boiler, tank | 43 | hours to service |
| 10 | igniter | 44 | minutes to shutdown |
| 11 | Active value or flue fan rpm | 45 | ignitions |
| 12 | flue fan rpm | 46 | Active temperature |
| 13, 14 | auger rpm set, actual | 47 | pellet sensor |
| 15 | 3-way valve (1 = hot water) | 48 | 1 = Fahrenheit |
| 16 | pump PWM % | 49 | sounds |
| **17** | **brazier: 0 clean, 100 closing, 101 opening, other = dirty** | 50 | sleep |
| 18 | profile / adaptive mode (>= 10) | 51 | summer mode |
| 19 | modbus address | 52-54 | WiFi probes 1-3 |
| 20, 21 | Active on/off, value | 56 | puffer setpoint |
| 22 | auto mode | 57 | tank (boiler) setpoint |
| 23, 24, 25 | eco stop, silent, chrono | 58 | sanitary setpoint |
| 26, 27 | room setpoint, boiler setpoint | 59 | return temperature |
| 28 | board temperature | 60 | antifreeze |
| 29 | power level + 10 | | |
| 30 | mainboard firmware (3 bytes) | | |

### Parameter frame (type 00)

Bytes: 2/3 room setpoint min/max, 4/5 boiler, 6/7 power, 8-13 / 14-19 / 20-25 front and ducted
fans (fitted, enabled, min, max, auto, off), 26 fan factor, 30 silent available, 31 silent minutes,
33/34 puffer, 35/36 tank, 37/38 sanitary setpoint min/max, 39 adaptive mode available.

### Extra frame (type 03) and the cells the app writes

| Index | Meaning | Written with |
|---|---|---|
| 0, 1 | air recipe (-2..+2 as 0-4), pellet recipe (-3..+3 as 0-6) | `WriteBancaDati|459|1|` / `|460|1|` |
| 2 | room input assignment | board inputs page |
| 3, 4, 5 | eco stop delay (s), hysteresis down, up | `148|2|`, `294|1|`, `295|1|` |
| 6, 7, 8, 20 | inputs NTC2, NTC3, NTC4, flow | board inputs page |
| 9, 10, 11 | boiler off, boiler on, pump on (°C) | `515`, `516`, `517` |
| 12, 13 | room hysteresis down, up | `288`, `289` |
| 14, 15 | boiler hysteresis | `296`, `297` |
| 16, 17 | **puffer hysteresis** | `298`, `299` |
| 18, 19 | tank hysteresis | `300`, `301` |
| 21, 22 | AUX relay function, output threshold | `365`, `583` |

### Database pages (type 02)

116 technician parameters on 6 pages, each with cell, size and range: flue fan speeds (page 2, 28
values), auger speeds (3, 23), times (4, 27), flue gas temperatures (5, 10), Active+ values (6,
18), room fans (8, 10). Each page has a second set "power 1-5 / cleaning" from cell 519 on for
the adaptive mode. The full list is in
[`data/maestro_spec.json`](../homeassistant/custom_components/mcz_maestro/data/maestro_spec.json).

Page 4 (times): the app divides by 1000 when it reads, but writes the input unscaled. The unit is
not clear, the bridge keeps this page read-only until it is checked on a stove.

## Writes

| Command | App function |
|---|---|
| `WriteParametri|34|1` / `|40` | on / off |
| `WriteParametri|34|49` / `|0` | load the auger / stop |
| `WriteParametri|36|<1-5>` | power level (the info frame reports it + 10) |
| `WriteParametri|37/38/39|<0-6>` | front / ducted fans (6 = auto) |
| `WriteParametri|40|<0/1>` | manual / auto regulation |
| `WriteParametri|41|`, `|45|`, `|35|` | eco stop, silent, Active |
| `WriteParametri|42/51/52/53/54|<°C x 2>` | room, boiler, puffer, tank, sanitary setpoint |
| `WriteParametri|43|0` | reset service hours |
| `WriteParametri|47|`, `|48|` | laboratory log on/off, interval (s) |
| `WriteParametri|49|`, `|50|` | Fahrenheit, sounds |
| `WriteParametri|57|<min>` | sleep (0 = cancel) |
| `WriteParametri|58|` | summer / winter |
| `WriteParametri|110|`, `|111|`, `|144|` | WiFi probe interval, summer interval, offset |
| `WriteParametri|148|`, `|154|` | pellet sensor, antifreeze |
| `WriteParametri|149|<0/10>` | adaptive mode |
| **`WriteParametri|151|1`** | **brazier cleaning ("MATIC" stoves)** |
| `WriteParametri|1108-1110|<°C>` | chrono T1-T3, **whole degrees, not x 2** (T1 5-33, T2 6-34, T3 7-35, T1 < T2 < T3) |
| `WriteParametri|1111|` | chronothermostat on/off |
| `WriteParametri|1|255`, `|2|255` | reset alarm, reset Active |
| `WriteParametri|46|<n>` | **select database n**. The app's factory reset sends the same command with the current database: expect every parameter to be reset to the values of database n |
| `WriteParametri|0|0` | boot mode (firmware update) |
| `WriteParametri|55|1` | sent by the hidden "10 taps on the logo" bypass |
| `WriteBancaDati|<cell>|<1/2>|<hex>` | database cell (2 or 4 hex digits) |
| `ScriviGiornoChrono|<day>|<24 hex>` | chrono day, 0 = Sunday, 48 half hours x 2 bits (00 off, 01 T1, 10 T2, 11 T3), most significant first |
| `SalvaDataOra|DDMMYYYYHHMM` | clock |
| `Diagnostica|100|1` ... `|100|0` | component test on ... off; in between `|0|<rpm>` flue fan, `|1|<rpm>` auger, `|6|` Active, `|2|0/1` igniter, `|3/4/5|<%>` fans, `|8|<%>` pump, `|9|0/1` 3-way valve |
| `CambioBaudSerial|1/2|<n>` | baud rate of the module's serial ports |
| `WriteCollaudo|128|<serial>^` | factory test: store the serial number |

The app's technician menu is unlocked with the PIN **0434**, checked in the app only. The
mainboard has no protection, so the bridge has its own (technician mode, see below).

Menu items without a command in this app version: chimney sweep function, flue gas probe
calibration, pump start temperature.

## Protection in the bridge

The ESP (`send_bridge_command`) and the integration apply the same rules to commands coming from
Home Assistant: one printable frame starting with `C|`, the start-up guard for writes, and the
**technician mode** for

- `WriteBancaDati` except the user cells of the app (148, 288, 289, 294-301, 459, 460, 515-517),
- `Diagnostica`, `CambioBaudSerial`, `WriteCollaudo`,
- `WriteParametri|0|`, `|46|`, `|55|`.

The technician mode is turned on with the PIN in Home Assistant and turns itself off after 15
minutes (both on the ESP and in the integration) and on every reboot of the ESP.
