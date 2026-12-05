"""Radio bridge for Inspire lamps (2.4 GHz remote) with an nRF24L01+, for the Inspire RF integration.

The lamps and their assumed state live in the Home Assistant integration (custom_components/inspire);
this component only queues and transmits commands and reports every new press of a remote.
Protocol: inspire_protocol.h and docs/protocol.md.
"""

import esphome.codegen as cg
import esphome.config_validation as cv
from esphome import automation, pins
from esphome.components import spi
from esphome.const import CONF_ID, CONF_TRIGGER_ID

CODEOWNERS = ["@agustinamu"]
DEPENDENCIES = ["spi"]
MULTI_CONF = False

CONF_CE_PIN = "ce_pin"
CONF_TRANSMIT = "transmit"
CONF_ON_RECEIVED = "on_received"

inspire_ns = cg.esphome_ns.namespace("inspire")
Inspire = inspire_ns.class_("Inspire", cg.Component, spi.SPIDevice)
ReceivedTrigger = inspire_ns.class_("ReceivedTrigger", automation.Trigger.template(cg.std_string, cg.int_, cg.bool_))

CONFIG_SCHEMA = (
    cv.Schema(
        {
            cv.GenerateID(): cv.declare_id(Inspire),
            cv.Required(CONF_CE_PIN): pins.gpio_output_pin_schema,
            # false: nothing goes on air, it is only logged (testing).
            cv.Optional(CONF_TRANSMIT, default=True): cv.boolean,
            # Every new press of a remote: variables remote ("A5 5A"), command (int), held (bool).
            cv.Optional(CONF_ON_RECEIVED): automation.validate_automation(
                {cv.GenerateID(CONF_TRIGGER_ID): cv.declare_id(ReceivedTrigger)}
            ),
        }
    )
    .extend(cv.COMPONENT_SCHEMA)
    .extend(spi.spi_device_schema(cs_pin_required=True, default_data_rate=8e6))
)


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    await cg.register_component(var, config)
    await spi.register_spi_device(var, config)
    ce = await cg.gpio_pin_expression(config[CONF_CE_PIN])
    cg.add(var.set_ce_pin(ce))
    cg.add(var.set_transmit(config[CONF_TRANSMIT]))
    for conf in config.get(CONF_ON_RECEIVED, []):
        trigger = cg.new_Pvariable(conf[CONF_TRIGGER_ID], var)
        await automation.build_automation(
            trigger,
            [(cg.std_string, "remote"), (cg.int_, "command"), (cg.bool_, "held")],
            conf,
        )
