"""Technician mode: shown as a switch, turned on with the PIN (service or panel)."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .bridge import MczError
from .entity import MczEntity


async def async_setup_entry(hass, entry, async_add_entities):
    lang = "de" if hass.config.language.startswith("de") else "en"
    async_add_entities([MczTechnicianSwitch(entry.entry_id, entry.runtime_data, lang)])


class MczTechnicianSwitch(MczEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:account-hard-hat"
    _watch = {"technician"}

    def __init__(self, entry_id, bridge, lang):
        super().__init__(entry_id, bridge, "technician_mode")
        self._attr_name = "Techniker-Modus" if lang == "de" else "Technician mode"

    @property
    def available(self):
        return True

    @property
    def is_on(self):
        return self.bridge.technician

    @property
    def extra_state_attributes(self):
        return {"until": self.bridge.technician_until.isoformat() if self.bridge.technician_until else None}

    async def async_turn_on(self, **kwargs):
        raise MczError("Technician mode needs the PIN: use the panel or mcz_maestro.unlock_technician")

    async def async_turn_off(self, **kwargs):
        await self.bridge.async_lock()
