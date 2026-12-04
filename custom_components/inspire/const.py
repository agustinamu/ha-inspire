"""Constants for the Inspire RF integration."""

DOMAIN = "inspire"
CONF_SERVICE = "service"  # bridge action in the esphome domain, e.g. inspire_inspire_send
CONF_REMOTE = "remote"  # remote ID: two hexadecimal bytes, "A5 5A"
SERVICE_SUFFIX = "_inspire_send"
EVENT_RECEIVED = "esphome.inspire_received"
SUBENTRY_LAMP = "lamp"
PAIRING_WINDOW_S = 60  # a remote heard less than this long ago can be paired
