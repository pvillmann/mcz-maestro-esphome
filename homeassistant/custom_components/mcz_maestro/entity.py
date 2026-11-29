"""Base entity: one device "MCZ Maestro" per stove, linked to the ESP."""

from __future__ import annotations

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from .bridge import MczBridge
from .const import DOMAIN


class MczEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    # Only these data keys update the entity (None = every change)
    _watch: set[str] | None = None

    def __init__(self, entry_id: str, bridge: MczBridge, key: str) -> None:
        self.bridge = bridge
        self._attr_unique_id = f"{entry_id}_{key}"
        via = None
        if bridge.device_id:
            device = dr.async_get(bridge.hass).async_get(bridge.device_id)
            if device:
                via = next(iter(device.identifiers), None)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="MCZ Maestro",
            manufacturer="MCZ",
            model="Maestro",
            via_device=via,
        )

    @property
    def available(self) -> bool:
        return self.bridge.available

    async def async_added_to_hass(self) -> None:
        def changed(keys: set[str]) -> None:
            if self._watch is None or not keys or keys & self._watch or "technician" in keys:
                self.async_write_ha_state()

        self.async_on_remove(self.bridge.add_listener(changed))
