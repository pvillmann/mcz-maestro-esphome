"""Sensors: alarm history, versions, chrono program, read-only parameters, bridge state."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from .catalog import parameter_pages, states
from .entity import MczEntity

DAYS = {"de": ["Sonntag", "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag"],
        "en": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]}


def _label(text: dict, lang: str) -> str:
    return text.get(lang) or text.get("de") or text.get("en") or text.get("it") or "?"


async def async_setup_entry(hass, entry, async_add_entities):
    bridge = entry.runtime_data
    lang = "de" if hass.config.language.startswith("de") else "en"
    entities = [MczAlarmSensor(entry.entry_id, bridge, lang), MczVersionSensor(entry.entry_id, bridge, "database_name", lang),
                MczVersionSensor(entry.entry_id, bridge, "database_revision", lang), MczVersionSensor(entry.entry_id, bridge, "serial_number", lang),
                MczBridgeSensor(entry.entry_id, bridge, lang)]
    entities += [MczChronoDaySensor(entry.entry_id, bridge, day, lang) for day in range(7)]
    for page_no, page in parameter_pages().items():
        if page["read_only"]:
            entities += [MczParameterSensor(entry.entry_id, bridge, page_no, page, f, lang) for f in page["fields"]]
    async_add_entities(entities)


class MczAlarmSensor(MczEntity, SensorEntity):
    _attr_icon = "mdi:alarm-light"
    _watch = {"alarms"}

    def __init__(self, entry_id, bridge, lang):
        super().__init__(entry_id, bridge, "alarm_history")
        self._lang = lang
        self._attr_name = "Letzter Alarm (Historie)" if lang == "de" else "Last alarm (history)"

    def _text(self, code):
        return states().get(code, {}).get(self._lang) or f"Code {code}"

    @property
    def native_value(self):
        alarms = self.bridge.data["alarms"]
        return self._text(alarms[0]["code"]) if alarms else None

    @property
    def extra_state_attributes(self):
        return {"alarms": [{"time": a["time"], "code": a["code"], "text": self._text(a["code"])} for a in self.bridge.data["alarms"]]}


class MczVersionSensor(MczEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _watch = {"versions"}
    NAMES = {"database_name": ("Datenbank", "Database"), "database_revision": ("Datenbank-Revision", "Database revision"),
             "serial_number": ("Seriennummer", "Serial number")}

    def __init__(self, entry_id, bridge, key, lang):
        super().__init__(entry_id, bridge, key)
        self._key = key
        self._attr_name = self.NAMES[key][0 if lang == "de" else 1]
        self._attr_icon = "mdi:database" if key.startswith("database") else "mdi:identifier"

    @property
    def native_value(self):
        return self.bridge.data["versions"].get(self._key)


class MczBridgeSensor(MczEntity, SensorEntity):
    """Last frame received from the ESP: shows that the bridge works."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:transit-connection-variant"
    _attr_device_class = "timestamp"
    _watch = {"info"}

    def __init__(self, entry_id, bridge, lang):
        super().__init__(entry_id, bridge, "last_frame")
        self._attr_name = "Letzter Rahmen" if lang == "de" else "Last frame"

    @property
    def available(self):
        return True

    @property
    def native_value(self):
        return self.bridge.last_frame

    @property
    def extra_state_attributes(self):
        return {"technician_mode": self.bridge.technician}


class MczChronoDaySensor(MczEntity, SensorEntity):
    """Chrono program of one day: state = number of switching periods, slots as attribute."""

    _attr_icon = "mdi:calendar-week"
    _watch = {"chrono"}

    def __init__(self, entry_id, bridge, day, lang):
        super().__init__(entry_id, bridge, f"chrono_day_{day}")
        self._day = day
        self._attr_name = f"Chrono {DAYS[lang][day]}"

    def _slots(self):
        days = self.bridge.data["chrono"].get("days") or []
        return days[self._day] if self._day < len(days) else None

    @property
    def native_value(self):
        slots = self._slots()
        if slots is None:
            return None
        periods, last = [], 0
        for i, s in enumerate(slots + [0]):
            if s and s != last:
                periods.append([i, s])
            last = s
        return len(periods)

    @property
    def extra_state_attributes(self):
        slots = self._slots()
        if slots is None:
            return None
        out, start = [], None
        for i, s in enumerate(slots + [0]):
            if start is not None and s != slots[start]:
                out.append({"from": f"{start // 2:02d}:{30 * (start % 2):02d}", "to": f"{i // 2:02d}:{30 * (i % 2):02d}", "level": f"T{slots[start]}"})
                start = None
            if s and start is None:
                start = i
        return {"slots": slots, "periods": out}


class MczParameterSensor(MczEntity, SensorEntity):
    """Read-only database parameter (page whose unit is not verified)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry_id, bridge, page_no, page, field, lang):
        super().__init__(entry_id, bridge, f"param_{page_no}_{field['index']}")
        self._page, self._index, self._divisor = page_no, field["index"], page["divisor"]
        self._watch = {f"page.{page_no}"}
        self._attr_name = f"{_label(page['label'], lang)}: {_label(field['label'], lang)}"
        self._attr_icon = page["icon"]
        self._attr_extra_state_attributes = {"cell": field["cell"], "bytes": field["bytes"], "app_divisor": page["divisor"]}

    @property
    def native_value(self):
        values = self.bridge.data["pages"].get(self._page) or []
        return values[self._index] if self._index < len(values) else None
