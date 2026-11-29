"""Numbers: the parameters of the technician menu (database pages of the app)."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory

from .catalog import parameter_pages
from .entity import MczEntity


def _label(text: dict, lang: str) -> str:
    return text.get(lang) or text.get("de") or text.get("en") or text.get("it") or "?"


async def async_setup_entry(hass, entry, async_add_entities):
    bridge = entry.runtime_data
    lang = "de" if hass.config.language.startswith("de") else "en"
    entities = []
    for page_no, page in parameter_pages().items():
        if page["read_only"]:
            continue
        for field in page["fields"]:
            entities.append(MczParameterNumber(entry.entry_id, bridge, page_no, page, field, lang))
    async_add_entities(entities)


class MczParameterNumber(MczEntity, NumberEntity):
    """One cell of the mainboard's database. Writing needs the technician mode."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1

    def __init__(self, entry_id, bridge, page_no, page, field, lang):
        super().__init__(entry_id, bridge, f"param_{page_no}_{field['index']}")
        self._page = page_no
        self._index = field["index"]
        self._watch = {f"page.{page_no}"}
        name = _label(field["label"], lang)
        if field.get("adaptive"):
            name += " (adaptiv)" if lang == "de" else " (adaptive)"
        self._attr_name = f"{_label(page['label'], lang)}: {name}"
        self._attr_native_min_value = field["min"]
        self._attr_native_max_value = field["max"]
        self._attr_extra_state_attributes = {"cell": field["cell"], "bytes": field["bytes"], "page": page_no, "index": field["index"]}
        self._attr_icon = page["icon"]

    @property
    def native_value(self):
        values = self.bridge.data["pages"].get(self._page) or []
        return values[self._index] if self._index < len(values) else None

    async def async_set_native_value(self, value: float) -> None:
        await self.bridge.async_write_page_field(self._page, self._index, int(value))
