"""ESPHome component for MCZ pellet stoves with the Maestro mainboard.

It talks to the mainboard over the serial link of the stove's WiFi module, with
the same protocol as the original firmware:
    sent:   <command>^\\r\\n        (e.g. C|RecuperoInfo^)
    reply:  hexadecimal fields separated by | and terminated by ^
The table of fields and parameters comes from the Chibald/maestrogateway project.
"""

from esphome import automation
import esphome.codegen as cg
from esphome.components import sensor, time, uart
import esphome.config_validation as cv
from esphome.const import CONF_ID, CONF_STATE, CONF_TIME_ID, CONF_TRIGGER_ID, CONF_VERSION

CODEOWNERS = ["@lexyan"]
DEPENDENCIES = ["uart"]

CONF_MCZ_MAESTRO_ID = "mcz_maestro_id"
CONF_ANNOUNCE = "announce"
CONF_MODULE_VERSION = "module_version"
CONF_WRITE_GUARD = "write_guard"
CONF_LANGUAGE = "language"
CONF_VIRTUAL_PROBE = "virtual_probe"
CONF_TEMPERATURE_SENSOR = "temperature_sensor"
CONF_PROBE = "probe"
CONF_REQUIRE_API = "require_api"
CONF_ON_FRAME = "on_frame"
CONF_TECHNICIAN_TIMEOUT = "technician_timeout"
CONF_COMMAND = "command"
CONF_CHECKED = "checked"

mcz_maestro_ns = cg.esphome_ns.namespace("mcz_maestro")
# Frames read in addition to the information frame (see MczAuxKind in mcz_maestro.h)
MczAuxKind = mcz_maestro_ns.enum("MczAuxKind")
AUX_EXTRA = MczAuxKind.AUX_EXTRA
AUX_PARAMS = MczAuxKind.AUX_PARAMS
AUX_VERSIONS = MczAuxKind.AUX_VERSIONS
AUX_PROBES = MczAuxKind.AUX_PROBES
AUX_ALARMS = MczAuxKind.AUX_ALARMS
MczMaestro = mcz_maestro_ns.class_(
    "MczMaestro", cg.PollingComponent, uart.UARTDevice
)
MczFrameTrigger = mcz_maestro_ns.class_(
    "MczFrameTrigger", automation.Trigger.template(cg.std_string, cg.std_string)
)
MczSendCommandAction = mcz_maestro_ns.class_("MczSendCommandAction", automation.Action)
MczTechnicianModeAction = mcz_maestro_ns.class_("MczTechnicianModeAction", automation.Action)

def _no_separator(value):
    """Version strings end up in a frame whose fields are separated by '|'."""
    value = cv.All(cv.string_strict, cv.Length(min=1, max=12))(value)
    if "|" in value or "^" in value:
        raise cv.Invalid("The characters | and ^ are not allowed")
    return value


def _unique_probes(value):
    numbers = [probe[CONF_PROBE] for probe in value]
    if len(set(numbers)) != len(numbers):
        raise cv.Invalid("Each virtual probe needs its own probe number (1, 2 or 3)")
    return value


VIRTUAL_PROBE_SCHEMA = cv.Schema(
    {
        # Sensor whose value is sent to the stove in place of the remote WiFi probe
        cv.Required(CONF_TEMPERATURE_SENSOR): cv.use_id(sensor.Sensor),
        # Probe simulated: 1, 2 or 3 (sent as 51, 52 or 53)
        cv.Optional(CONF_PROBE, default=1): cv.int_range(min=1, max=3),
        cv.Optional(CONF_VERSION, default="1.9.9"): _no_separator,
        # Send only while a Home Assistant API client is connected
        cv.Optional(CONF_REQUIRE_API, default=True): cv.boolean,
    }
)

CONFIG_SCHEMA = (
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(MczMaestro),
            # Announce the module to the mainboard at start-up, like the original firmware
            cv.Optional(CONF_ANNOUNCE, default=True): cv.boolean,
            cv.Optional(CONF_MODULE_VERSION, default="1.2.6"): _no_separator,
            # No parameter is written to the stove during this delay after boot
            cv.Optional(
                CONF_WRITE_GUARD, default="20s"
            ): cv.positive_time_period_milliseconds,
            # Language of the texts published by the text sensors
            cv.Optional(CONF_LANGUAGE, default="en"): cv.one_of("en", "fr", "de", lower=True),
            # Time source used by the "set_time" button and by sync_time()
            cv.Optional(CONF_TIME_ID): cv.use_id(time.RealTimeClock),
            # Technician mode of the bridge turns itself off after this time (0 = never)
            cv.Optional(
                CONF_TECHNICIAN_TIMEOUT, default="15min"
            ): cv.positive_time_period_milliseconds,
            # Every frame from the mainboard: variables frame and command (the request
            # it answers). Used to bridge the full protocol to Home Assistant.
            cv.Optional(CONF_ON_FRAME): automation.validate_automation(
                {cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(MczFrameTrigger)}
            ),
            # One probe, or a list of up to three (one per probe number)
            cv.Optional(CONF_VIRTUAL_PROBE): cv.All(
                cv.ensure_list(VIRTUAL_PROBE_SCHEMA),
                cv.Length(min=1, max=3),
                _unique_probes,
            ),
        }
    )
    .extend(cv.polling_component_schema("15s"))
    .extend(uart.UART_DEVICE_SCHEMA)
)

FINAL_VALIDATE_SCHEMA = uart.final_validate_device_schema(
    "mcz_maestro", baud_rate=115200, require_tx=True, require_rx=True
)

# Schema fragment shared by all the platforms of this component
HUB_CHILD_SCHEMA = cv.Schema(
    {cv.GenerateID(CONF_MCZ_MAESTRO_ID): cv.use_id(MczMaestro)}
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await uart.register_uart_device(var, config)

    cg.add(var.set_announce(config[CONF_ANNOUNCE]))
    cg.add(var.set_module_version(config[CONF_MODULE_VERSION]))
    cg.add(var.set_write_guard(config[CONF_WRITE_GUARD]))
    cg.add(var.set_technician_timeout(config[CONF_TECHNICIAN_TIMEOUT]))
    for conf in config.get(CONF_ON_FRAME, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(
            trigger, [(cg.std_string, "frame"), (cg.std_string, "command")], conf
        )
    if config[CONF_LANGUAGE] == "fr":
        cg.add_define("MCZ_MAESTRO_LANG_FR")
    elif config[CONF_LANGUAGE] == "de":
        cg.add_define("MCZ_MAESTRO_LANG_DE")

    if CONF_TIME_ID in config:
        time_ = await cg.get_variable(config[CONF_TIME_ID])
        cg.add(var.set_time(time_))

    for probe in config.get(CONF_VIRTUAL_PROBE, []):
        source = await cg.get_variable(probe[CONF_TEMPERATURE_SENSOR])
        cg.add(
            var.add_probe(
                probe[CONF_PROBE],
                source,
                probe[CONF_VERSION],
                probe[CONF_REQUIRE_API],
            )
        )


@automation.register_action(
    "mcz_maestro.send_command",
    MczSendCommandAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(MczMaestro),
            cv.Required(CONF_COMMAND): cv.templatable(cv.string),
            # Checked like the Home Assistant bridge: protected commands need the
            # technician mode. checked: false sends the command as is.
            cv.Optional(CONF_CHECKED, default=True): cv.boolean,
        },
        key=CONF_COMMAND,
    ),
    synchronous=True,
)
async def send_command_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    templ = await cg.templatable(config[CONF_COMMAND], args, cg.std_string)
    cg.add(var.set_command(templ))
    cg.add(var.set_checked(config[CONF_CHECKED]))
    return var


@automation.register_action(
    "mcz_maestro.technician_mode",
    MczTechnicianModeAction,
    cv.maybe_simple_value(
        {
            cv.GenerateID(): cv.use_id(MczMaestro),
            cv.Required(CONF_STATE): cv.templatable(cv.boolean),
        },
        key=CONF_STATE,
    ),
    synchronous=True,
)
async def technician_mode_to_code(config, action_id, template_arg, args):
    var = cg.new_Pvariable(action_id, template_arg)
    await cg.register_parented(var, config[CONF_ID])
    templ = await cg.templatable(config[CONF_STATE], args, bool)
    cg.add(var.set_state(templ))
    return var
