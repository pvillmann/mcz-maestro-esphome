"""Generate data/states.json for the Home Assistant integration from the state texts of
the ESPHome component (state_text() in mcz_maestro.cpp), so both show the same texts.

    python3 tools/gen_states.py
"""
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).parents[1]
src = (ROOT / "components/mcz_maestro/mcz_maestro.cpp").read_text()
body = src[src.index("static const char *state_text(uint32_t state)"):]
body = body[:body.index("\n}\n")]
states = {}
for m in re.finditer(r'((?:case \d+:\s*)+)return MCZ_T\("([^"]*)", "([^"]*)", "([^"]*)"\)', body):
    for code in re.findall(r"case (\d+):", m.group(1)):
        states[int(code)] = {"en": m.group(2), "fr": m.group(3), "de": m.group(4)}
out = ROOT / "homeassistant/custom_components/mcz_maestro/data/states.json"
out.write_text(json.dumps(dict(sorted(states.items())), ensure_ascii=False, indent=1))
print(f"{len(states)} states -> {out}")
