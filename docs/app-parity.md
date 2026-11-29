# Parity with the MCZ Maestro app

Every function of the app (menus as in version 1.x of `it.fluidsoft.mcz.maestro`) and where it is
in Home Assistant. **ESP** = native entity of the ESPHome component (works without the integration,
good for automations). **Panel** = page of the MCZ Maestro panel. **Entity/Service** = the
`mcz_maestro` integration.

| App | Command | ESP | Integration |
|---|---|---|---|
| Home: on/off | `34` | switch `power` | Panel Home |
| Home: setpoints room/boiler/puffer/tank/sanitary | `42/51/52/53/54` | numbers `setpoint`, `boiler_setpoint`, `puffer_setpoint`, `boiler_tank_setpoint`, `sanitary_setpoint` | Panel Home |
| Home: power level, auto/manual | `36`, `40` | number `power`, select `control_mode` | Panel Home |
| Fans 1-3, silent | `37-39`, `45` | selects `fan`, `ducted_fan_1/2`, switch `silent_mode` | Panel Fans |
| Date/time | `SalvaDataOra` | button `set_time` | Panel |
| °C/°F, sounds | `49`, `50` | number `temperature_unit`, switch `sounds` | Panel |
| Board inputs | extra 2, 6-8, 20 | select `room_input` | Panel (read), cells via technician |
| WiFi probe interval/offset | `110`, `111`, `144` | selects `wifi_probe_*`, virtual probe | Panel |
| Eco stop on/off, delay, hysteresis | `41`, cells 148/294/295 | switch `eco_mode`, numbers `eco_stop_delay`, `eco_stop_hysteresis`, `eco_stop_hysteresis_up` | Panel |
| Sleep | `57` | number `sleep` | Panel |
| Chrono on/off, T1-T3 | `1111`, `1108-1110` | switch `chronothermostat`, numbers `chrono_t1..3` (whole °C now) | Panel |
| Chrono week program | `ScriviGiornoChrono`, `RecuperoGiornoChrono` | – | **Panel week painter**, sensors `chrono_*`, service `set_chrono_day` |
| Load auger | `34=49` | button `load_auger` | Panel (confirm) |
| Recipes air/pellet | cells 459/460 | selects `air_recipe`, `pellet_recipe` | Panel |
| Adaptive mode | `149` | number `profile` | Panel |
| Summer/winter | `58` | select `season_mode` | Panel |
| Pellet sensor | `148` | switch `pellet_sensor` | Panel |
| **Brazier cleaning** | `151=1`, field 17 | **button `brazier_cleaning`, text `brazier`** | Panel (animated state) |
| System temperatures + hysteresis | cells 288-301, 515-517 | numbers (see `number` platform) | Panel |
| Antifreeze | `154` | number `antifreeze` | Panel |
| Technician: parameters (6 pages, 116 values) | `RecuperoBancaDati`, `WriteBancaDati` | – (RAM) | **Panel pages**, 89 numbers + 27 sensors, service `write_page_field` |
| Technician: Active on/off, reset | `35`, `2=255` | switch `active_mode`, button `reset_active` | Panel |
| Technician: board outputs | cells 365, 583 | – | Panel |
| Technician: component test | `Diagnostica` | – | Panel (warning, confirm) |
| Technician: select database / factory reset | `46` | – | Panel (type YES), select (read-only) |
| Technician: reset service hours | `43=0` | button `reset_service` | Panel |
| Technician: last alarms | `RecuperaAllarmi` | text `alarm_history`, `last_alarm` | Panel, sensor with history |
| Technician: operating hours | info 37-45 | sensors | Panel |
| Technician: serial baud | `CambioBaudSerial` | – | Terminal only (can cut the link) |
| Technician: laboratory log | `47`, `48` | – | Terminal |
| Software versions, info | `RecuperoVersioneSW`, info | text sensors | Panel, sensors |
| Alarm reset | `1=255` | button `reset_alarm` | Panel |
| – | any command | `mcz_maestro.send_command` action | Panel terminal, service `send_command` |

Not in the app version analysed: chimney sweep function, flue gas probe calibration, pump start
temperature (menu entries without a page).
