"""Select: database (technician menu)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory

from .entity import MczEntity


async def async_setup_entry(hass, entry, async_add_entities):
    lang = "de" if hass.config.language.startswith("de") else "en"
    async_add_entities([MczDatabaseSelect(entry.entry_id, entry.runtime_data, lang)])


class MczDatabaseSelect(MczEntity, SelectEntity):
    """Database (stove model profile) of the mainboard. Read-only here: switching it is a
    technician action with confirmation in the panel."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_icon = "mdi:database-cog"
    _watch = {"database_names", "info"}

    def __init__(self, entry_id, bridge, lang):
        super().__init__(entry_id, bridge, "database")
        self._attr_name = "Datenbank (Profil)" if lang == "de" else "Database (profile)"

    @property
    def options(self):
        return self.bridge.data["database_names"].get("names") or ["-"]

    @property
    def current_option(self):
        names = self.bridge.data["database_names"].get("names") or []
        selected = self.bridge.data["info"].get("database") or self.bridge.data["database_names"].get("selected")
        return names[selected - 1] if selected and 0 < selected <= len(names) else None

    async def async_select_option(self, option: str) -> None:
        from .bridge import MczError

        raise MczError("Switching the database is done in the panel (technician menu)")
