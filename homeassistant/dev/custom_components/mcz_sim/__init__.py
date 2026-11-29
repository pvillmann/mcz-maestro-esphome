"""Stove simulator for developing the MCZ Maestro integration without a stove.

Behaves like an ESP with the mcz_maestro bridge: offers the ESPHome actions
esphome.mcz_sim_mcz_command / esphome.mcz_sim_mcz_technician and fires
esphome.mcz_frame for every reply. configuration.yaml:  mcz_sim:
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import time

from homeassistant.core import HomeAssistant, ServiceCall

DOMAIN = "mcz_sim"
NODE = "mcz_sim"

# Real information frame of an M°HYDRO 1.44 board (stove off)
INFO = ("01|00|01|00|00|003a|30|67|85|8d|00|0096|0000|0000|0000|00|00|00|01|29|01|0060|01|01|00|00|0a|8c|4b|0f|"
        "010a0a|1c|0b|35|1d|0b|07ea|023088e1|005c72f3|00204bbc|001e5dc3|0022b38b|00eb6d97|0000|012b|0db3|0000|00|"
        "00|00|00|00|ff|ff|ff|ff|88|56|ff|ff|01")

# extra frame: recipes 2/3, eco stop 300 s, system temperatures, hysteresis
EXTRA = [2, 3, 0, 300, 2, 2, 0, 0, 0, 0x56, 0x51, 0x4B, 1, 1, 2, 2, 20, 3, 4, 4, 0, 0, 0x32]
EXTRA_CELLS = {459: 0, 460: 1, 148: 3, 294: 4, 295: 5, 515: 9, 516: 10, 517: 11, 288: 12, 289: 13,
               296: 14, 297: 15, 298: 16, 299: 17, 300: 18, 301: 19, 365: 21, 583: 22}
# setpoint and option limits (one byte each)
PARAMS = [0, 0, 5, 35, 5, 90, 1, 5, 1, 1, 0, 6, 6, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 0, 1, 30, 0,
          40, 80, 20, 80, 20, 80, 1]
# write parameter -> info field (1-based) it shows up in
PARAM_FIELD = {41: 23, 45: 24, 1111: 25, 52: 56, 51: 27, 53: 57, 54: 58, 42: 26, 58: 51, 37: 2, 38: 3, 39: 4,
               148: 47, 154: 60, 50: 49, 57: 50, 35: 20, 40: 22, 49: 48, 149: 18}
PROTECTED = ("C|Diagnostica|", "C|CambioBaudSerial|", "C|WriteCollaudo|", "C|WriteParametri|0|",
             "C|WriteParametri|46|", "C|WriteParametri|55|")
USER_CELLS = {148, 288, 289, 294, 295, 296, 297, 298, 299, 300, 301, 459, 460, 515, 516, 517}


def _hexlist(values, width=2):
    return "|".join(f"{v:0{width}x}" for v in values)


class Stove:
    def __init__(self, hass: HomeAssistant, spec: dict) -> None:
        self.hass = hass
        self.info = [int(v, 16) for v in INFO.split("|")[1:]]
        self.extra = list(EXTRA)
        self.pages = {}
        self.cells = {}
        for page, pg in spec["db_pages"].items():
            values = []
            for f in pg["fields"]:
                values.append(min(f["max"], max(f["min"], (f["min"] + f["max"]) // 3)))
                self.cells[f["cell"]] = (int(page), len(values) - 1)
            self.pages[int(page)] = values
        day = [0] * 12 + [1] * 4 + [2] * 20 + [3] * 8 + [0] * 4
        self.chrono = [list(day) for _ in range(7)]
        self.chrono_t = [16, 19, 21]
        now = int(time.time())
        self.alarms = [(65, now - 7 * 86400), (66, now - 30 * 86400), (61, now - 90 * 86400)]
        self.technician = False
        self.diag = False

    def field(self, number, value=None):
        if value is not None:
            self.info[number - 1] = value
        return self.info[number - 1]

    def info_frame(self):
        widths = [len(v) for v in INFO.split("|")[1:]]
        return "01|" + "|".join(f"{v:0{w}x}" for v, w in zip(self.info, widths, strict=True))

    async def fire(self, frame, command):
        self.hass.bus.async_fire("esphome.mcz_frame", {"frame": frame, "command": command})

    async def handle(self, command: str):
        await asyncio.sleep(0.15)
        if command.startswith(PROTECTED) or (command.startswith("C|WriteBancaDati|") and int(command.split("|")[2]) not in USER_CELLS):
            if not self.technician:
                return  # refused by the bridge, like the ESP
        parts = command.split("|")
        name = parts[1]
        reply = None
        if name == "RecuperoInfo":
            reply = self.info_frame()
        elif name == "RecuperoParametri":
            reply = "00|" + "".join(f"{v:02x}" for v in PARAMS)
        elif name == "RecuperoParametriExtra":
            reply = "03|" + "|".join(f"{v:04x}" if i == 3 else f"{v:02x}" for i, v in enumerate(self.extra))
        elif name == "RecuperoBancaDati":
            reply = "02|" + _hexlist(self.pages.get(int(parts[2]), []), 4)
        elif name == "RecuperoGiornoChrono":
            from_slots = lambda s: "".join(f"{int(''.join(f'{x:02b}' for x in s)[i:i + 8], 2):02x}" for i in range(0, 96, 8))  # noqa: E731
            reply = "04|" + "|".join(from_slots(d) for d in self.chrono) + "|" + _hexlist(self.chrono_t)
        elif name == "RecuperaAllarmi":
            reply = "0A|" + "|".join(f"{c:02x}|{t:08x}" for c, t in self.alarms) + "|00|ffffffff"
        elif name == "RecuperoVersioneSW":
            reply = "0E|00000000TEST|010a0a|4d435a204859445220312e3434|0c|MCZ-000000000000|*|1.2.4|000000000000|1.2.6|1.3|1.9.9|3|3"
        elif name == "RecuperoElencoBancheDati":
            names = ["HYDRO 15", "HYDRO 18", "HYDRO 22"]
            reply = "0D|01|" + "|".join(n.encode().hex() for n in names)
        elif name == "RecuperoSondeWiFi":
            reply = "0B|05|0f|00000000|00|00|00|00|00"
        elif name == "WriteParametri":
            param, value = int(parts[2]), int(parts[3])
            if param == 34:
                self.field(1, {1: 1, 40: 0, 49: 0, 0: 0}.get(value, 0))
                if value == 1:
                    self.hass.loop.call_later(20, lambda: self.field(1, 7))
            elif param == 151:
                self.field(17, 101)
                self.hass.loop.call_later(8, lambda: self.field(17, 100))
                self.hass.loop.call_later(16, lambda: self.field(17, 0))
            elif param == 36:
                self.field(29, value)
            elif param == 1 and value == 255:
                self.field(1, 0)
            elif param in (1108, 1109, 1110):
                self.chrono_t[param - 1108] = value
            elif param in PARAM_FIELD:
                self.field(PARAM_FIELD[param], value)
            reply = self.info_frame()
        elif name == "WriteBancaDati":
            cell, value = int(parts[2]), int(parts[4], 16)
            if cell in EXTRA_CELLS:
                self.extra[EXTRA_CELLS[cell]] = value
            elif cell in self.cells:
                page, index = self.cells[cell]
                self.pages[page][index] = value
            reply = None
        elif name == "ScriviGiornoChrono":
            day, text = int(parts[2]), parts[3]
            bits = "".join(f"{int(text[i:i + 2], 16):08b}" for i in range(0, 24, 2))
            self.chrono[day] = [int(bits[i:i + 2], 2) for i in range(0, 96, 2)]
        elif name == "Diagnostica":
            self.diag = int(parts[3]) == 1 if parts[2] == "100" else self.diag
            self.field(1, 30 if self.diag else 0)
            reply = self.info_frame()
        elif name == "SalvaDataOra":
            reply = "AA|" + parts[2]
        if reply:
            await self.fire(reply, command)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    path = Path(__file__).resolve().parents[3] / "custom_components/mcz_maestro/data/maestro_spec.json"
    spec = await hass.async_add_executor_job(lambda: json.loads(path.read_text()))
    stove = Stove(hass, spec)

    async def command(call: ServiceCall) -> None:
        hass.async_create_task(stove.handle(call.data["command"]))

    async def technician(call: ServiceCall) -> None:
        stove.technician = bool(call.data["state"])

    hass.services.async_register("esphome", f"{NODE}_mcz_command", command)
    hass.services.async_register("esphome", f"{NODE}_mcz_technician", technician)

    async def poll():
        while True:
            await stove.fire(stove.info_frame(), "C|RecuperoInfo")
            await asyncio.sleep(15)

    hass.async_create_background_task(poll(), "mcz_sim poll")
    return True
