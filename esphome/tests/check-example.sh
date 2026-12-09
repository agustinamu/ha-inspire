#!/bin/sh
# What a new user does: the ESPHome Builder wizard's device (ESP32-C3) plus esphome/example.yaml, validated
# with the package and the component downloaded from GitHub at the release in example.yaml (so that tag
# must already be pushed). Usage: esphome/tests/check-example.sh [esphome executable]
set -eu
ESPHOME=${1:-esphome}
PYTHON=$(dirname "$(command -v "$ESPHOME")")/python
DIR=$(mktemp -d)
trap 'rm -rf "$DIR"' EXIT
"$PYTHON" - "$DIR/bridge.yaml" <<'PY'
import sys

from esphome.components.noise import generate_encryption_key
from esphome.wizard import wizard_file

with open(sys.argv[1], "w") as f:
    f.write(wizard_file(name="inspire-bridge", platform="ESP32", board="esp32-c3-devkitm-1", ssid="!secret wifi_ssid",
                        psk="!secret wifi_password", api_encryption_key=generate_encryption_key()))
PY
printf 'wifi_ssid: ci\nwifi_password: ci-password\n' > "$DIR/secrets.yaml"
cat "$(dirname "$0")/../example.yaml" >> "$DIR/bridge.yaml"
"$ESPHOME" config "$DIR/bridge.yaml" > "$DIR/out.txt" 2>&1 || { cat "$DIR/out.txt"; exit 1; }
grep -E '^(INFO|WARNING)' "$DIR/out.txt"
