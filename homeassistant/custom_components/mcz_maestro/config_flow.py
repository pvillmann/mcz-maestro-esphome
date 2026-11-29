"""Config flow: pick the ESP (ESPHome device with the mcz_maestro bridge)."""

from __future__ import annotations

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import device_registry as dr

from .const import (
    CONF_DEVICE_ID,
    CONF_NODE,
    CONF_PANEL,
    CONF_PIN,
    CONF_TECHNICIAN_MINUTES,
    DEFAULT_PIN,
    DEFAULT_TECHNICIAN_MINUTES,
    DOMAIN,
    SERVICE_COMMAND,
)


class MczMaestroConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        devices = self._esphome_devices()
        errors = {}
        if user_input is not None:
            entry_id = user_input["esphome"]
            node, device_id, title = devices[entry_id]
            if not self.hass.services.has_service("esphome", f"{node}_{SERVICE_COMMAND}"):
                errors["base"] = "no_bridge"
            else:
                await self.async_set_unique_id(f"{DOMAIN}_{node}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=title,
                    data={CONF_NODE: node, CONF_DEVICE_ID: device_id},
                    options={CONF_PIN: user_input[CONF_PIN], CONF_TECHNICIAN_MINUTES: DEFAULT_TECHNICIAN_MINUTES, CONF_PANEL: True},
                )
        if not devices:
            return await self.async_step_manual()
        # Devices that already offer the bridge action first
        choices = {k: v[2] for k, v in sorted(devices.items(), key=lambda kv: not self.hass.services.has_service("esphome", f"{kv[1][0]}_{SERVICE_COMMAND}"))}
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required("esphome"): vol.In(choices),
                vol.Required(CONF_PIN, default=DEFAULT_PIN): str,
            }),
            errors=errors,
        )

    async def async_step_manual(self, user_input=None) -> ConfigFlowResult:
        """Node name typed in, for ESPs not (yet) set up as ESPHome devices here."""
        errors = {}
        if user_input is not None:
            node = user_input["node"].strip().replace("-", "_")
            if not self.hass.services.has_service("esphome", f"{node}_{SERVICE_COMMAND}"):
                errors["base"] = "no_bridge"
            else:
                await self.async_set_unique_id(f"{DOMAIN}_{node}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=node, data={CONF_NODE: node, CONF_DEVICE_ID: None},
                    options={CONF_PIN: user_input[CONF_PIN], CONF_TECHNICIAN_MINUTES: DEFAULT_TECHNICIAN_MINUTES, CONF_PANEL: True})
        return self.async_show_form(step_id="manual", data_schema=vol.Schema({
            vol.Required("node"): str, vol.Required(CONF_PIN, default=DEFAULT_PIN): str}), errors=errors)

    def _esphome_devices(self) -> dict[str, tuple[str, str | None, str]]:
        registry = dr.async_get(self.hass)
        out = {}
        for entry in self.hass.config_entries.async_entries("esphome"):
            name = entry.data.get("device_name")
            if not name:
                continue
            devices = dr.async_entries_for_config_entry(registry, entry.entry_id)
            out[entry.entry_id] = (name.replace("-", "_"), devices[0].id if devices else None, entry.title)
        return out

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return MczMaestroOptionsFlow()


class MczMaestroOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({
                vol.Required(CONF_PIN, default=o.get(CONF_PIN, DEFAULT_PIN)): str,
                vol.Required(CONF_TECHNICIAN_MINUTES, default=o.get(CONF_TECHNICIAN_MINUTES, DEFAULT_TECHNICIAN_MINUTES)): vol.All(int, vol.Range(1, 120)),
                vol.Required(CONF_PANEL, default=o.get(CONF_PANEL, True)): bool,
            }),
        )
