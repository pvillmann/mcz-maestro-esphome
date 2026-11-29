"""Tests of the protocol module (no Home Assistant needed): python3 -m pytest homeassistant/tests"""

import importlib.util
import pathlib
import sys
from datetime import datetime

import pytest

_PATH = pathlib.Path(__file__).parents[1] / "custom_components" / "mcz_maestro" / "protocol.py"
_spec = importlib.util.spec_from_file_location("protocol", _PATH)
p = importlib.util.module_from_spec(_spec)
sys.modules["protocol"] = p
_spec.loader.exec_module(p)

# Information frame of an M°HYDRO 1.44 board (MCZ hydro stove), stove off, 29.11.2026 11:53
INFO = (
    "01|00|01|00|00|003a|30|67|85|8d|00|0096|0000|0000|0000|00|00|00|01|29|01|0060|01|01|00|00|0a|8c|4b|0f|"
    "010a0a|1c|0b|35|1d|0b|07ea|023088e1|005c72f3|00204bbc|001e5dc3|0022b38b|00eb6d97|0000|012b|0db3|0000|00|"
    "00|00|00|00|ff|ff|ff|ff|88|56|ff|ff|01"
)


def test_info_frame_of_a_real_stove():
    info = p.decode_info(p.parse_frame(INFO)).as_dict()
    assert info["state"] == 0
    assert info["fume_temperature"] == 58
    assert info["room_temperature"] == 24.0
    assert info["puffer_temperature"] == 51.5
    assert info["boiler_temperature"] == 66.5
    assert info["firmware"] == "1.10.10"
    assert info["clock"] == "2026-11-29 11:53"
    assert info["puffer_setpoint"] == 68.0
    assert info["return_temperature"] is None  # 255: no probe
    assert info["wifi_probes"] == [None, None, None]
    assert info["ignitions"] == 3507
    assert info["hours_total"] == pytest.approx(10204.22, abs=0.01)
    assert info["antifreeze"] == 1
    assert info["power_level"] == 5


def test_url_encoded_separator():
    assert p.parse_frame("01%7C00%7C01").fields == ["00", "01"]


def test_bad_frame():
    with pytest.raises(p.ProtocolError):
        p.parse_frame("hello")


def test_write_database_padding():
    assert p.write_database(298, 1, 3) == "C|WriteBancaDati|298|1|03"
    assert p.write_database(148, 2, 300) == "C|WriteBancaDati|148|2|012c"
    with pytest.raises(p.ProtocolError):
        p.write_database(298, 1, 256)
    with pytest.raises(p.ProtocolError):
        p.write_database(298, 3, 1)


def test_write_parameter():
    assert p.write_parameter(151, 1) == "C|WriteParametri|151|1"


def test_protected_commands():
    assert not p.is_protected("C|WriteBancaDati|298|1|03")  # puffer hysteresis: user cell
    assert not p.is_protected("C|WriteBancaDati|459|1|02")  # air recipe
    assert p.is_protected("C|WriteBancaDati|64|2|0898")  # flue fan power 1: calibration
    assert p.is_protected("C|WriteBancaDati|2980|1|03")
    assert p.is_protected("C|WriteParametri|46|1")
    assert p.is_protected("C|Diagnostica|100|1")
    assert not p.is_protected("C|WriteParametri|151|1")
    assert not p.is_protected("C|WriteParametri|460|1")  # not 46
    assert not p.is_protected("C|RecuperoBancaDati|2")


def test_validate_command():
    assert p.validate_command("C|RecuperoInfo") == "C|RecuperoInfo"
    for bad in ("RecuperoInfo", "C|Info^C|WriteParametri|46|1", "C|\nx", "C|" + "x" * 300):
        with pytest.raises(p.ProtocolError):
            p.validate_command(bad)


def test_chrono_round_trip():
    slots = [0] * 12 + [1] * 4 + [2] * 20 + [3] * 8 + [0] * 4
    text = p.encode_chrono_day(slots)
    assert len(text) == 24
    assert p.decode_chrono_day(text) == slots


def test_chrono_encoding_matches_app():
    # The app sends 2 bits per half hour, most significant first: T1 at 00:00 -> 0x40
    assert p.encode_chrono_day([1] + [0] * 47).startswith("40")
    assert p.write_chrono_day(0, [3] * 48) == "C|ScriviGiornoChrono|0|" + "ff" * 12


def test_chrono_frame():
    day = p.encode_chrono_day([2] * 48)
    frame = p.parse_frame("04|" + "|".join([day] * 7) + "|10|14|16")
    chrono = p.decode_chrono(frame)
    assert chrono["days"][6] == [2] * 48
    assert (chrono["t1"], chrono["t2"], chrono["t3"]) == (16, 20, 22)


def test_alarms_sorted_and_empty_slots_skipped():
    frame = p.parse_frame("0A|41|6920f1a0|17|69300000|00|ffffffff")
    alarms = p.decode_alarms(frame)
    assert [a["code"] for a in alarms] == [0x17, 0x41]


def test_extra_frame_mapping():
    frame = p.parse_frame("03|02|03|00|012c|02|02|00|00|00|56|51|4b|01|01|02|02|05|03|04|04|00|00|32")
    extra = p.decode_extra(frame)
    assert extra["air_recipe"] == 2 and extra["pellet_recipe"] == 3
    assert extra["eco_stop_delay"] == 300
    assert extra["boiler_off_temperature"] == 0x56
    assert (extra["puffer_hysteresis_down"], extra["puffer_hysteresis_up"]) == (5, 3)
    assert extra["output_temperature_threshold"] == 0x32


def test_params_frame_is_a_byte_string():
    params = p.decode_params(p.parse_frame("00|0000051e0a5a0105010100060a00"))
    assert params["room_setpoint_min"] == 0x05 and params["room_setpoint_max"] == 0x1E
    assert params["fans"][0]["fitted"] is True


def test_versions_and_names():
    v = p.decode_versions(p.parse_frame("0E|00000000TEST|010a0a|4d435a2048594452|0c|MCZ-01|*|1.2.4|D8BF|1.2.6|1.3|1.0|3|3"))
    assert v["firmware"] == "1.10.10"
    assert v["database_name"] == "MCZ HYDR"
    assert v["database_revision"] == 12
    names = p.decode_database_names(p.parse_frame("0D|02|4d4f444f31|4d4f444f32"))
    assert names == {"selected": 2, "names": ["MODO1", "MODO2"]}


def test_set_date_time():
    assert p.set_date_time(datetime(2026, 11, 29, 8, 5)) == "C|SalvaDataOra|291120260805"
