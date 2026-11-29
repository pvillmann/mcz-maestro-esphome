"""Constants of the MCZ Maestro integration."""

DOMAIN = "mcz_maestro"

# Event fired by the ESP for every frame of the mainboard (on_frame -> homeassistant.event)
EVENT_FRAME = "esphome.mcz_frame"
# ESPHome actions of the ESP config: esphome.<node>_mcz_command / esphome.<node>_mcz_technician
SERVICE_COMMAND = "mcz_command"
SERVICE_TECHNICIAN = "mcz_technician"

CONF_NODE = "node"
CONF_DEVICE_ID = "device_id"
CONF_PIN = "pin"
CONF_TECHNICIAN_MINUTES = "technician_minutes"
CONF_PANEL = "panel"

DEFAULT_PIN = "0434"  # technician PIN of the MCZ app
DEFAULT_TECHNICIAN_MINUTES = 15

REPLY_TIMEOUT = 6  # seconds
REFRESH_SETTINGS = 3600  # seconds: extra frame, chrono, alarms
REFRESH_PAGES = 6 * 3600  # seconds: database pages

PANEL_URL = "mcz-maestro"
PANEL_JS = "/mcz_maestro_static/mcz-maestro-panel.js"
