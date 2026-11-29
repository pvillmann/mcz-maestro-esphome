"""Maestro serial protocol: encode commands, decode replies.

No Home Assistant imports: this module is tested on its own.

Frames (the ESP sends ``C|<command>^`` to the mainboard and passes every reply on):

    reply   = <type> "|" field ("|" field)*        type: two hex digits
    field   = hexadecimal number (or text for a few frames)

Reply types, with the command that asks for them:

    00  RecuperoParametri          limits and fitted options, one byte each
    01  RecuperoInfo               live values (also the answer to every WriteParametri)
    02  RecuperoBancaDati|<page>   one database page, values in the order of the page
    03  RecuperoParametriExtra|11  recipes, inputs, eco stop, system temperatures
    04  RecuperoGiornoChrono       chrono program of the 7 days + T1/T2/T3
    0A  RecuperaAllarmi            alarm history: (state, unix time) pairs
    0B  RecuperoSondeWiFi          settings of the WiFi room probes
    0D  RecuperoElencoBancheDati   database list: selected index + names (hex ASCII)
    0E  RecuperoVersioneSW         serial number, versions, access point (masked by the ESP)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

# Reply types
TYPE_PARAMS = "00"
TYPE_INFO = "01"
TYPE_DATABASE = "02"
TYPE_EXTRA = "03"
TYPE_CHRONO = "04"
TYPE_ALARMS = "0A"
TYPE_PROBES = "0B"
TYPE_DATABASE_NAMES = "0D"
TYPE_VERSIONS = "0E"

# Read commands and the reply type they produce
CMD_PARAMS = "C|RecuperoParametri"
CMD_INFO = "C|RecuperoInfo"
CMD_EXTRA = "C|RecuperoParametriExtra|11"
CMD_CHRONO = "C|RecuperoGiornoChrono"
CMD_ALARMS = "C|RecuperaAllarmi"
CMD_PROBES = "C|RecuperoSondeWiFi"
CMD_DATABASE_NAMES = "C|RecuperoElencoBancheDati"
CMD_VERSIONS = "C|RecuperoVersioneSW"

READ_COMMANDS = {
    CMD_PARAMS: TYPE_PARAMS,
    CMD_INFO: TYPE_INFO,
    CMD_EXTRA: TYPE_EXTRA,
    CMD_CHRONO: TYPE_CHRONO,
    CMD_ALARMS: TYPE_ALARMS,
    CMD_PROBES: TYPE_PROBES,
    CMD_DATABASE_NAMES: TYPE_DATABASE_NAMES,
    CMD_VERSIONS: TYPE_VERSIONS,
}

# Database pages (RecuperoBancaDati|<page>) shown by the MCZ app
DATABASE_PAGES = (2, 3, 4, 5, 6, 8)

# Database cells the app offers outside its technician menu (same list as the ESP bridge):
# eco stop, system temperatures and hysteresis, recipes
USER_CELLS = frozenset({148, 288, 289, 294, 295, 296, 297, 298, 299, 300, 301, 459, 460, 515, 516, 517})

# Commands that need the technician mode (same list as the ESP bridge)
PROTECTED_PREFIXES = (
    "C|Diagnostica|",
    "C|CambioBaudSerial|",
    "C|WriteCollaudo|",
    "C|WriteParametri|0|",
    "C|WriteParametri|46|",
    "C|WriteParametri|55|",
)

CHRONO_SLOTS = 48  # half hours per day
CHRONO_DAYS = 7  # 0 = Sunday ... 6 = Saturday, as in the MCZ app


class ProtocolError(ValueError):
    """Malformed frame or value out of range."""


@dataclass
class Frame:
    """A decoded reply: its type and the raw text fields after the type."""

    type: str
    fields: list[str]

    def hex(self, index: int) -> int | None:
        """Field as a hexadecimal number, None if absent or not a number."""
        if index >= len(self.fields):
            return None
        try:
            return int(self.fields[index], 16)
        except ValueError:
            return None

    def hex_values(self) -> list[int | None]:
        return [self.hex(i) for i in range(len(self.fields))]


def parse_frame(frame: str) -> Frame:
    """Split a reply into type and fields. The separator may arrive URL encoded."""
    text = frame.replace("%7C", "|").strip().rstrip("^")
    if len(text) < 2 or (len(text) > 2 and text[2] != "|"):
        raise ProtocolError(f"not a reply frame: {frame[:40]!r}")
    kind = text[:2].upper()
    rest = text[3:]
    return Frame(kind, rest.split("|") if rest else [])


def is_protected(command: str) -> bool:
    if command.startswith("C|WriteBancaDati|"):
        cell = command.split("|")[2]
        return not (cell.isdigit() and int(cell) in USER_CELLS)
    return command.startswith(PROTECTED_PREFIXES)


def validate_command(command: str) -> str:
    """One frame, printable ASCII, starting with C|. Same rules as the ESP."""
    if not command.startswith("C|") or not 3 <= len(command) <= 200:
        raise ProtocolError("command must start with C| and be 3-200 characters long")
    if any(c == "^" or not 0x20 <= ord(c) <= 0x7E for c in command):
        raise ProtocolError("command must be printable ASCII without ^")
    return command


# ----------------------------------------------------------------------------- commands


def write_parameter(param: int, value: int) -> str:
    if not 0 <= param <= 0xFFFF:
        raise ProtocolError(f"parameter out of range: {param}")
    return f"C|WriteParametri|{int(param)}|{int(value)}"


def write_database(cell: int, size: int, value: int) -> str:
    """WriteBancaDati|<cell>|<bytes>|<value as 2 or 4 hex digits>."""
    if size not in (1, 2):
        raise ProtocolError(f"cell size must be 1 or 2 bytes: {size}")
    limit = 0xFF if size == 1 else 0xFFFF
    if not 0 <= value <= limit:
        raise ProtocolError(f"value {value} does not fit {size} byte(s)")
    return f"C|WriteBancaDati|{int(cell)}|{size}|{value:0{size * 2}x}"


def read_database(page: int) -> str:
    return f"C|RecuperoBancaDati|{int(page)}"


def diagnostics(item: int, value: int) -> str:
    """Component test: Diagnostica|100|1 enters, |100|0 leaves, |<item>|<value> drives."""
    return f"C|Diagnostica|{int(item)}|{int(value)}"


def set_date_time(when: datetime) -> str:
    return "C|SalvaDataOra|" + when.strftime("%d%m%Y%H%M")


def encode_chrono_day(slots: list[int]) -> str:
    """48 half hours, 0 = off, 1 = T1, 2 = T2, 3 = T3 -> 24 hex digits (2 bits per slot)."""
    if len(slots) != CHRONO_SLOTS or any(s not in (0, 1, 2, 3) for s in slots):
        raise ProtocolError("a chrono day has 48 slots with values 0-3")
    bits = "".join(f"{s:02b}" for s in slots)
    return "".join(f"{int(bits[i:i + 8], 2):02x}" for i in range(0, len(bits), 8))


def decode_chrono_day(text: str) -> list[int]:
    try:
        bits = "".join(f"{int(text[i:i + 2], 16):08b}" for i in range(0, len(text), 2))
    except ValueError as err:
        raise ProtocolError(f"bad chrono day {text!r}") from err
    slots = [int(bits[i:i + 2], 2) for i in range(0, len(bits), 2)]
    return (slots + [0] * CHRONO_SLOTS)[:CHRONO_SLOTS]


def write_chrono_day(day: int, slots: list[int]) -> str:
    if not 0 <= day < CHRONO_DAYS:
        raise ProtocolError("day must be 0 (Sunday) to 6 (Saturday)")
    return f"C|ScriviGiornoChrono|{day}|{encode_chrono_day(slots)}"


# ------------------------------------------------------------------------------ replies


def _temp(value: int | None) -> float | None:
    """Temperatures are sent x 2. 255 (127.5 °C) means no probe."""
    if value is None or value == 255:
        return None
    return value / 2


@dataclass
class Info:
    """Information frame (type 01). Field numbers are 1-based like the ESP component."""

    raw: list[int | None] = field(default_factory=list)

    def get(self, number: int) -> int | None:
        index = number - 1
        return self.raw[index] if 0 <= index < len(self.raw) else None

    def as_dict(self) -> dict:
        g = self.get
        hours = lambda n: None if g(n) is None else round(g(n) / 3600, 2)  # noqa: E731
        power = g(29)
        fw = g(30)
        return {
            "state": g(1),
            "fan_front": g(2),
            "fan_ducted_1": g(3),
            "fan_ducted_2": g(4),
            "fume_temperature": g(5),
            "room_temperature": _temp(g(6)),
            "room_thermostat": g(6) == 250,
            "puffer_temperature": _temp(g(7)),
            "boiler_temperature": _temp(g(8)),
            "tank_temperature": _temp(g(9)),
            "igniter": g(10),
            "active_or_fume_rpm": g(11),
            "fume_fan_rpm": g(12),
            "auger_rpm_set": g(13),
            "auger_rpm": g(14),
            "valve_3way": g(15),
            "pump_pwm": g(16),
            "brazier": g(17),
            "profile": g(18),
            "modbus_address": g(19),
            "active_mode": g(20),
            "active_value": g(21),
            "auto_mode": g(22),
            "eco_stop": g(23),
            "silent_mode": g(24),
            "chrono": g(25),
            "room_setpoint": _temp(g(26)),
            "boiler_setpoint": _temp(g(27)),
            "board_temperature": _temp(g(28)),
            "power_level": None if power is None else power - 10,
            "firmware": None if fw is None else f"{fw >> 16 & 0xFF}.{fw >> 8 & 0xFF}.{fw & 0xFF}",
            "database": g(31),
            "clock": _clock(g),
            "hours_total": hours(37),
            "hours_power": [hours(n) for n in range(38, 43)],
            "hours_to_service": g(43),
            "minutes_to_shutdown": g(44),
            "ignitions": g(45),
            "active_temperature": _temp(g(46)),
            "pellet_sensor": g(47),
            "fahrenheit": g(48) == 1,
            "sounds": g(49),
            "sleep": g(50),
            "summer_mode": g(51),
            "wifi_probes": [_temp(g(n)) for n in (52, 53, 54)],
            "puffer_setpoint": _temp(g(56)),
            "tank_setpoint": _temp(g(57)),
            "sanitary_setpoint": _temp(g(58)),
            "return_temperature": _temp(g(59)),
            "antifreeze": g(60),
        }


def _clock(g) -> str | None:
    parts = [g(n) for n in (36, 35, 34, 32, 33)]
    if any(p is None for p in parts):
        return None
    year, month, day, hour, minute = parts
    return f"{year:04d}-{month:02d}-{day:02d} {hour:02d}:{minute:02d}"


def decode_info(frame: Frame) -> Info:
    return Info(frame.hex_values())


def decode_params(frame: Frame) -> dict:
    """RecuperoParametri (type 00): one byte per value."""
    text = "".join(frame.fields)
    values = [int(text[i:i + 2], 16) for i in range(0, len(text) - 1, 2)]
    v = lambda i: values[i] if i < len(values) else None  # noqa: E731

    def fan(base):
        return {"fitted": v(base) == 1, "enabled": v(base + 1), "min": v(base + 2), "max": v(base + 3),
                "auto": v(base + 4), "off": v(base + 5)}

    return {
        "raw": values,
        "room_setpoint_min": v(2), "room_setpoint_max": v(3),
        "boiler_setpoint_min": v(4), "boiler_setpoint_max": v(5),
        "power_min": v(6), "power_max": v(7),
        "fans": [fan(8), fan(14), fan(20)],
        "fan_factor": v(26),
        "silent_available": v(30) == 1, "silent_minutes": v(31),
        "puffer_setpoint_min": v(33), "puffer_setpoint_max": v(34),
        "tank_setpoint_min": v(35), "tank_setpoint_max": v(36),
        "sanitary_setpoint_min": v(37), "sanitary_setpoint_max": v(38),
        "adaptive_available": v(39) == 1,
    }


# RecuperoParametriExtra|11 (type 03): index -> (key, cell written by the app, bytes)
EXTRA_FIELDS = {
    0: ("air_recipe", 459, 1),
    1: ("pellet_recipe", 460, 1),
    2: ("room_input", None, 1),
    3: ("eco_stop_delay", 148, 2),
    4: ("eco_stop_hysteresis_down", 294, 1),
    5: ("eco_stop_hysteresis_up", 295, 1),
    6: ("input_ntc2", None, 1),
    7: ("input_ntc3", None, 1),
    8: ("input_ntc4", None, 1),
    9: ("boiler_off_temperature", 515, 1),
    10: ("boiler_on_temperature", 516, 1),
    11: ("pump_on_temperature", 517, 1),
    12: ("room_hysteresis_down", 288, 1),
    13: ("room_hysteresis_up", 289, 1),
    14: ("boiler_hysteresis_down", 296, 1),
    15: ("boiler_hysteresis_up", 297, 1),
    16: ("puffer_hysteresis_down", 298, 1),
    17: ("puffer_hysteresis_up", 299, 1),
    18: ("tank_hysteresis_down", 300, 1),
    19: ("tank_hysteresis_up", 301, 1),
    20: ("input_flow", None, 1),
    21: ("relay_aux", 365, 1),
    22: ("output_temperature_threshold", 583, 1),
}


def decode_extra(frame: Frame) -> dict:
    values = frame.hex_values()
    out = {key: (values[i] if i < len(values) else None) for i, (key, _, _) in EXTRA_FIELDS.items()}
    out["raw"] = values
    return out


def decode_database(frame: Frame, divisor: int = 1) -> list[int | None]:
    """A database page: values in the order of the page (the app divides page 4 by 1000)."""
    return frame.hex_values()


def decode_chrono(frame: Frame) -> dict:
    days = [decode_chrono_day(frame.fields[d]) if d < len(frame.fields) else [0] * CHRONO_SLOTS
            for d in range(CHRONO_DAYS)]
    temps = [frame.hex(i) for i in (7, 8, 9)]
    return {"days": days, "t1": temps[0], "t2": temps[1], "t3": temps[2]}


def decode_alarms(frame: Frame) -> list[dict]:
    """(state, unix time) pairs, newest first. ffffffff = empty slot."""
    alarms = []
    for i in range(0, len(frame.fields) - 1, 2):
        if frame.fields[i + 1].lower() == "ffffffff":
            continue
        code, stamp = frame.hex(i), frame.hex(i + 1)
        if code is None or stamp is None:
            continue
        alarms.append({"code": code, "time": datetime.fromtimestamp(stamp, UTC).isoformat()})
    alarms.sort(key=lambda a: a["time"], reverse=True)
    return alarms


def _ascii(text: str) -> str:
    try:
        return bytes.fromhex(text).decode("ascii", "replace").strip().strip("\x00")
    except ValueError:
        return text


def decode_database_names(frame: Frame) -> dict:
    selected = frame.hex(0)
    names = [_ascii(t) for t in frame.fields[1:]]
    return {"selected": None if selected in (None, 255) else selected, "names": names}


def decode_versions(frame: Frame) -> dict:
    f = lambda i: frame.fields[i] if i < len(frame.fields) else None  # noqa: E731
    fw = f(1) or ""
    firmware = None
    if len(fw) >= 6:
        firmware = f"{int(fw[0:2], 16)}.{int(fw[2:4], 16)}.{int(fw[4:6], 16)}"
    revision = frame.hex(3)
    return {
        "serial_number": f(0),
        "firmware": firmware,
        "database_name": _ascii(f(2)) if f(2) else None,
        "database_revision": revision,
        "access_point": f(4),
        "wifi_direct_version": f(6),
        "wifi_remote_mac": f(7),
        "wifi_remote_version": f(8),
        "bootloader": f(9),
        "probe_version": f(10),
        "baud_1": f(11),
        "baud_2": f(12),
    }


def decode_probes(frame: Frame) -> dict:
    v = frame.hex_values()
    g = lambda i: v[i] if i < len(v) else None  # noqa: E731
    return {"interval": g(0), "summer_interval": g(1), "last_seen": g(2), "signal": g(6), "offset": g(7), "raw": v}


DECODERS = {
    TYPE_PARAMS: decode_params,
    TYPE_EXTRA: decode_extra,
    TYPE_CHRONO: decode_chrono,
    TYPE_ALARMS: decode_alarms,
    TYPE_PROBES: decode_probes,
    TYPE_DATABASE_NAMES: decode_database_names,
    TYPE_VERSIONS: decode_versions,
}
