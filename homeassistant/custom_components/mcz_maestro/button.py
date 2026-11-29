"""Button: read every frame of the app again."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from .entity import MczEntity


async def async_setup_entry(hass, entry, async_add_entities):
    lang = "de" if hass.config.language.startswith("de") else "en"
    async_add_entities([MczRefreshButton(entry.entry_id, entry.runtime_data, lang)])


class MczRefreshButton(MczEntity, ButtonEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:refresh"

    def __init__(self, entry_id, bridge, lang):
        super().__init__(entry_id, bridge, "refresh_all")
        self._attr_name = "Alles neu lesen" if lang == "de" else "Read everything"

    async def async_press(self) -> None:
        await self.bridge.async_refresh("all")
