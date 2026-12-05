"""The ESPHome bridge files point at the release they ship in, so integration and firmware stay in step."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_bridge_refs_match_the_integration_version():
    version = json.loads((ROOT / "custom_components/inspire/manifest.json").read_text())["version"]
    for path, pattern in (
        ("esphome/inspire-bridge.yaml", r"github://agustinamu/ha-inspire@(\S+)"),
        ("esphome/example.yaml", r"ref: (\S+)"),
    ):
        assert re.findall(pattern, (ROOT / path).read_text()) == [f"v{version}"], path
