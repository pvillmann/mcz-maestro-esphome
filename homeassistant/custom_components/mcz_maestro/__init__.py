"""MCZ Maestro: the MCZ app in Home Assistant, through an ESP with the mcz_maestro component.

The ESP replaces the stove's cloud module. It passes commands from Home Assistant to the
mainboard (action <node>_mcz_command) and reports every frame of the mainboard as the event
esphome.mcz_frame. This integration decodes all frames, offers every function of the MCZ
Maestro app as entities, services and a panel that looks like the app.
"""

from __future__ import annotations

from datetime import timedelta
import logging
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval

from . import protocol as p
from .bridge import MczBridge, MczError
from .catalog import catalog, parameter_pages
from .const import (
    CONF_DEVICE_ID,
    CONF_NODE,
    CONF_PANEL,
    CONF_PIN,
    CONF_TECHNICIAN_MINUTES,
    DEFAULT_PIN,
    DEFAULT_TECHNICIAN_MINUTES,
    DOMAIN,
    PANEL_JS,
    PANEL_URL,
    REFRESH_PAGES,
    REFRESH_SETTINGS,
)

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]

type MczConfigEntry = ConfigEntry[MczBridge]


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    # The data files are read once, outside the event loop
    await hass.async_add_executor_job(catalog)
    await hass.http.async_register_static_paths(
        [StaticPathConfig("/mcz_maestro_static", str(Path(__file__).parent / "frontend"), cache_headers=False)]
    )
    _register_websocket(hass)
    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MczConfigEntry) -> bool:
    options = {**entry.data, **entry.options}
    bridge = MczBridge(
        hass,
        options[CONF_NODE],
        options.get(CONF_DEVICE_ID),
        options.get(CONF_PIN, DEFAULT_PIN),
        int(options.get(CONF_TECHNICIAN_MINUTES, DEFAULT_TECHNICIAN_MINUTES)),
    )
    await bridge.async_start()
    entry.runtime_data = bridge

    async def _settings(_now=None):
        await bridge.async_refresh("settings")
        await bridge.async_refresh("chrono")
        await bridge.async_refresh("alarms")

    async def _pages(_now=None):
        await bridge.async_refresh("pages")

    async def _initial(_now=None):
        await bridge.async_refresh("all")

    entry.async_create_background_task(hass, _initial(), "mcz_maestro initial read")
    entry.async_on_unload(async_track_time_interval(hass, _settings, timedelta(seconds=REFRESH_SETTINGS)))
    entry.async_on_unload(async_track_time_interval(hass, _pages, timedelta(seconds=REFRESH_PAGES)))
    entry.async_on_unload(entry.add_update_listener(_reload))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if options.get(CONF_PANEL, True):
        await panel_custom.async_register_panel(
            hass,
            frontend_url_path=PANEL_URL,
            webcomponent_name="mcz-maestro-panel",
            sidebar_title="MCZ Maestro",
            sidebar_icon="mdi:fireplace",
            module_url=PANEL_JS,
            config={"entry_id": entry.entry_id},
            require_admin=False,
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MczConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
        frontend.async_remove_panel(hass, PANEL_URL, warn_if_unknown=False)
    return unloaded


async def _reload(hass: HomeAssistant, entry: MczConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _bridge(hass: HomeAssistant, entry_id: str | None = None) -> MczBridge:
    entries = [e for e in hass.config_entries.async_loaded_entries(DOMAIN)]
    for entry in entries:
        if entry_id is None or entry.entry_id == entry_id:
            return entry.runtime_data
    raise MczError("MCZ Maestro is not set up")


# ---------------------------------------------------------------------------- websocket
def _register_websocket(hass: HomeAssistant) -> None:
    for handler in (ws_catalog, ws_state, ws_subscribe, ws_write, ws_page_write, ws_chrono_write,
                    ws_refresh, ws_unlock, ws_lock, ws_command):
        websocket_api.async_register_command(hass, handler)


def _errors(func):
    async def wrapper(hass, connection, msg):
        try:
            await func(hass, connection, msg)
        except MczError as err:
            connection.send_error(msg["id"], "mcz_error", str(err))
        except (ValueError, p.ProtocolError) as err:
            connection.send_error(msg["id"], "invalid", str(err))

    return wrapper


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/catalog", vol.Optional("entry_id"): str})
@callback
def ws_catalog(hass, connection, msg):
    connection.send_result(msg["id"], catalog())


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/state", vol.Optional("entry_id"): str})
@websocket_api.async_response
@_errors
async def ws_state(hass, connection, msg):
    connection.send_result(msg["id"], _bridge(hass, msg.get("entry_id")).snapshot())


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/subscribe", vol.Optional("entry_id"): str})
@websocket_api.async_response
@_errors
async def ws_subscribe(hass, connection, msg):
    bridge = _bridge(hass, msg.get("entry_id"))

    @callback
    def forward(changed: set[str]) -> None:
        connection.send_message(websocket_api.event_message(msg["id"], {"changed": sorted(changed), **bridge.snapshot()}))

    connection.subscriptions[msg["id"]] = bridge.add_listener(forward)
    connection.send_result(msg["id"])
    forward(set())


@websocket_api.websocket_command({
    vol.Required("type"): "mcz_maestro/write", vol.Optional("entry_id"): str,
    vol.Required("page"): str, vol.Required("control"): str, vol.Optional("value"): vol.Any(int, float, bool, None),
})
@websocket_api.async_response
@_errors
async def ws_write(hass, connection, msg):
    page = catalog()["pages"].get(msg["page"])
    control = next((c for c in (page or {}).get("controls", []) if c["id"] == msg["control"]), None)
    if control is None or "write" not in control:
        raise MczError("Unknown control")
    if page.get("technician") and not connection.user.is_admin:
        raise MczError("Only administrators can use the technician menu")
    value = msg.get("value")
    if control.get("type") == "number" and value is not None and not control["min"] <= float(value) <= control["max"]:
        raise MczError(f"{value} is outside {control['min']}-{control['max']}")
    await _bridge(hass, msg.get("entry_id")).async_write(control["write"], value)
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): "mcz_maestro/page_write", vol.Optional("entry_id"): str,
    vol.Required("page"): int, vol.Required("index"): int, vol.Required("value"): int,
})
@websocket_api.require_admin
@websocket_api.async_response
@_errors
async def ws_page_write(hass, connection, msg):
    await _bridge(hass, msg.get("entry_id")).async_write_page_field(msg["page"], msg["index"], msg["value"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({
    vol.Required("type"): "mcz_maestro/chrono_write", vol.Optional("entry_id"): str,
    vol.Required("day"): vol.All(int, vol.Range(0, 6)),
    vol.Required("slots"): vol.All([vol.All(int, vol.Range(0, 3))], vol.Length(min=48, max=48)),
})
@websocket_api.async_response
@_errors
async def ws_chrono_write(hass, connection, msg):
    await _bridge(hass, msg.get("entry_id")).async_write_chrono_day(msg["day"], msg["slots"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/refresh", vol.Optional("entry_id"): str, vol.Optional("what", default="all"): str})
@websocket_api.async_response
@_errors
async def ws_refresh(hass, connection, msg):
    await _bridge(hass, msg.get("entry_id")).async_refresh(msg["what"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/unlock", vol.Optional("entry_id"): str, vol.Required("pin"): str})
@websocket_api.require_admin
@websocket_api.async_response
@_errors
async def ws_unlock(hass, connection, msg):
    await _bridge(hass, msg.get("entry_id")).async_unlock(msg["pin"])
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/lock", vol.Optional("entry_id"): str})
@websocket_api.async_response
@_errors
async def ws_lock(hass, connection, msg):
    await _bridge(hass, msg.get("entry_id")).async_lock()
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): "mcz_maestro/command", vol.Optional("entry_id"): str, vol.Required("command"): str})
@websocket_api.require_admin
@websocket_api.async_response
@_errors
async def ws_command(hass, connection, msg):
    bridge = _bridge(hass, msg.get("entry_id"))
    if not bridge.technician:
        raise MczError("The terminal needs the technician mode (PIN)")
    frame = await bridge.async_send(msg["command"].strip())
    connection.send_result(msg["id"], {"type": frame.type, "fields": frame.fields} if frame else None)


# ---------------------------------------------------------------------------- services
def _register_services(hass: HomeAssistant) -> None:
    async def write_parameter(call: ServiceCall) -> None:
        await _bridge(hass).async_write({"param": call.data["parameter"]}, call.data["value"])

    async def write_database(call: ServiceCall) -> None:
        await _bridge(hass).async_write({"cell": call.data["cell"], "bytes": call.data["bytes"]}, call.data["value"])

    async def write_page_field(call: ServiceCall) -> None:
        await _bridge(hass).async_write_page_field(call.data["page"], call.data["index"], call.data["value"])

    async def set_chrono_day(call: ServiceCall) -> None:
        await _bridge(hass).async_write_chrono_day(call.data["day"], call.data["slots"])

    async def refresh(call: ServiceCall) -> None:
        await _bridge(hass).async_refresh(call.data.get("what", "all"))

    async def unlock(call: ServiceCall) -> None:
        await _bridge(hass).async_unlock(call.data["pin"])

    async def lock(call: ServiceCall) -> None:
        await _bridge(hass).async_lock()

    async def send_command(call: ServiceCall) -> dict:
        frame = await _bridge(hass).async_send(call.data["command"])
        return {"type": frame.type, "fields": frame.fields} if frame else {}

    pages = list(parameter_pages())
    hass.services.async_register(DOMAIN, "write_parameter", write_parameter, vol.Schema(
        {vol.Required("parameter"): vol.All(int, vol.Range(0, 65535)), vol.Required("value"): int}))
    hass.services.async_register(DOMAIN, "write_database", write_database, vol.Schema(
        {vol.Required("cell"): vol.All(int, vol.Range(0, 65535)), vol.Required("bytes"): vol.In([1, 2]),
         vol.Required("value"): vol.All(int, vol.Range(0, 65535))}))
    hass.services.async_register(DOMAIN, "write_page_field", write_page_field, vol.Schema(
        {vol.Required("page"): vol.In(pages), vol.Required("index"): int, vol.Required("value"): int}))
    hass.services.async_register(DOMAIN, "set_chrono_day", set_chrono_day, vol.Schema(
        {vol.Required("day"): vol.All(int, vol.Range(0, 6)),
         vol.Required("slots"): vol.All([vol.All(int, vol.Range(0, 3))], vol.Length(min=48, max=48))}))
    hass.services.async_register(DOMAIN, "refresh", refresh, vol.Schema({vol.Optional("what", default="all"): cv.string}))
    hass.services.async_register(DOMAIN, "unlock_technician", unlock, vol.Schema({vol.Required("pin"): cv.string}))
    hass.services.async_register(DOMAIN, "lock_technician", lock)
    hass.services.async_register(DOMAIN, "send_command", send_command, vol.Schema({vol.Required("command"): cv.string}),
                                 supports_response=SupportsResponse.OPTIONAL)
