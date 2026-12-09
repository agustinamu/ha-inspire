# Inspire RF for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/agustinamu/ha-inspire/actions/workflows/validate.yml/badge.svg)](https://github.com/agustinamu/ha-inspire/actions/workflows/validate.yml)

Control **Inspire ceiling lamps with the white 2.4 GHz RF remote** from Home Assistant, through a small
ESP32 + nRF24L01+ bridge running ESPHome. Lamps are added from the UI: press the lamp's remote, give it a
name, done. No limit on the number of lamps, no firmware change per lamp, and the original remote keeps
working (Home Assistant follows it).

> **Status: early.** Tested with one remote model (chip PL51WT020) and three lamps.
> Inspire lamps sold with other remotes (for example the *Gdansk* range) use a different protocol: see
> [Inspire Gateway](https://github.com/PricelessToolkit/Inspire_Gateway) for those.

## Tested lamps

| Lamp | Remote |
|---|---|
| Inspire **Piazo**, 48 cm, 2700–6500 K CCT ([Leroy Merlin 92403446](https://www.leroymerlin.es/productos/plafon-led-de-techo-con-mando-redondo-48-cm-marron-piazo-inspire-regulable-de-2700k-a-6500k-cct-8800-lm-92403446.html)) | White rectangular remote (ON / OFF at the top), 2.4 GHz, 10 buttons, 2 × AAA |
| Inspire **Piazo**, 38 cm, 2700–6500 K CCT ([Leroy Merlin 92403445](https://www.leroymerlin.es/productos/plafon-led-de-techo-con-mando-redondo-38-cm-marron-piazo-inspire-regulable-de-2700k-a-6500k-cct-5400-lm-92403445.html)) | Same remote |

Other Inspire CCT lamps sold with the same remote will probably work: pair it and check that the
light follows the remote. If yours works (or does not), please open an issue with the model.

## How it works

![Home Assistant calls the action inspire_send of the bridge and gets the event inspire_received from it over Wi-Fi; the bridge sends to the lamp by 2.4 GHz radio as its remote would, and hears every press of the remote, which keeps working](docs/overview.svg)

- The remote has no absolute commands: only on, off, brighter, dimmer, warmer, cooler, night light, a
  30-minute timer and two *cycle* buttons that jump between presets. The lamp never reports its state.
- The integration keeps an **assumed state** per lamp (8 brightness steps, 10 colour-temperature steps)
  and turns a target ("50 %, 2700 K") into the right number of steps. When it does not know where an axis
  is (after a restart, a held button or the remote's *colour cycle* button), the next change first goes to
  the nearest end and counts from there.
- Every press of the original remote is heard by the bridge and applied to the assumed state, so the light
  in Home Assistant follows the remote.

![The 8 brightness steps plus the night light, the 10 colour-temperature steps from 2700 K to 6500 K, and how a target is reached: the difference in steps when the position is known; first to the nearest end, then counting, when it is not](docs/assumed-state.svg)

## Requirements

- Home Assistant 2025.4 or newer.
- A bridge: an ESP32 running ESPHome with an nRF24L01+ radio. Its firmware is in this repository,
  in [`esphome/`](esphome/); see [The bridge](#the-bridge).
- To install that firmware: the ESPHome Device Builder add-on, or ESPHome on a computer if your
  Home Assistant has no add-ons.

## The bridge

### Hardware

- ESP32-C3 SuperMini.
- nRF24L01+ with amplifier (PA+LNA and SMA antenna) and its regulator adapter (HW-200 or similar: an
  8-pin socket with an AMS1117 3.3 V regulator).
- 7 short wires (26 AWG), a soldering iron and a multimeter.
- A USB-C **data** cable for the first install (some cables only charge). Afterwards any 5 V USB
  charger powers it.

![Bridge wiring: ESP32-C3 SuperMini to the HW-200 nRF24 adapter](docs/wiring.svg)

| nRF24 adapter | ESP32-C3 |
|---------------|----------|
| VCC | 5V |
| GND | GND |
| SCK | GPIO4 |
| MISO | GPIO5 |
| MOSI | GPIO6 |
| CSN | GPIO7 |
| CE | GPIO10 |
| IRQ | not connected |

- VCC goes to 5V: the adapter's regulator makes the 3.3 V, because the C3's own one cannot take the
  amplifier's peaks.
- Solder following the silkscreen, not the pin position: the order changes between batches.
- Before powering it, check with a multimeter that every pin of the adapter's header reaches its
  pin on the nRF24 module: a broken trace leaves the nRF24 silent.
- Other pins work too: set them in the `pin_*` substitutions of your device. Avoid GPIO8/9 (boot) and
  18/19 (USB).

### Firmware

It is installed from the **ESPHome Device Builder** add-on of Home Assistant.

1. **+ New device**, give it a name (for example `inspire-bridge`) and pick **ESP32-C3**. Skip the
   install for now.
2. **Edit** the new device and add [`esphome/example.yaml`](esphome/example.yaml) at the end. Keep what
   the wizard wrote (API key, Wi-Fi). Change the `pin_*` substitutions only if you wired it differently.
3. **Install** it over USB the first time:
   - *Plug into this computer* works in Chrome or Edge with Home Assistant opened over HTTPS.
   - Otherwise, *Manual download* → *Factory format*, and flash that file from
     [web.esphome.io](https://web.esphome.io) (*Connect* → *Install*).
   - If no serial port shows up, hold the C3's **BOOT** button while plugging in the USB cable.

   Later installs go over Wi-Fi (*Wirelessly*).
4. In its **Logs**, the line `nRF24 ready` must appear. If you see `The nRF24 does not answer`, see
   [Troubleshooting](#troubleshooting).
5. **Add it to Home Assistant**: **Settings → Devices & services** shows it as a discovered ESPHome
   device; add it. If it asks for the encryption key, it is in the device's YAML (`api:` → `encryption:`
   → `key:`). It needs no extra permissions (leave *Allow the device to perform Home Assistant actions*
   off).

The firmware only sends and listens; the lamps and their state live in the integration.

### Updating

- The integration updates from HACS.
- The firmware only needs reinstalling when the [release notes](https://github.com/agustinamu/ha-inspire/releases)
  say so: then change the `ref` in your device to the new version and install it.

## Installation

**HACS (recommended):**

[![Open your Home Assistant instance and open this repository inside HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=agustinamu&repository=ha-inspire&category=integration)

Or by hand: HACS → ⋮ → Custom repositories → `https://github.com/agustinamu/ha-inspire`, type *Integration*.
Install **Inspire RF** and restart Home Assistant.

**Manual:** copy `custom_components/inspire` into your `config/custom_components/` and restart.

## Setup

1. **Settings → Devices & services → Add integration → Inspire RF**, and pick the bridge: the list
   shows the ESPHome devices that have the `inspire_send` action. Or:

   [![Open your Home Assistant instance and start setting up Inspire RF.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=inspire)

2. In the integration, **Add lamp**, and press any button on the lamp's remote: it is picked up on its own
   (remotes that already have a lamp are ignored). The remote must be within range of the bridge. If nothing
   is heard in 30 seconds you can listen again or type the remote ID (two hexadecimal bytes, like `A5 5A`).
   Nothing is done on the lamp: it must already work with its remote, and the bridge talks to it as that
   remote.
3. Give it a name. The lamp appears as a device.

Each lamp has:

| Entity | |
|---|---|
| Light | On/off, brightness and colour temperature (2700–6500 K). Brightness below ~6 % is the night light. |
| Night light | The remote's moon button: dimmer than the lowest step, fully warm. |
| Off in 30 min | The remote's timer button. Disabled by default. |

## What to expect

- Each step takes about 0.5 s on air, so a big change (for example from night light to 100 %) takes a few
  seconds. The first command after a while is slower: the idle lamp needs a longer burst to hear it.
- Several lamps can share one bridge; their commands are queued.
- If Home Assistant or the bridge is offline while someone uses the remote, or the remote is out of the
  bridge's range, those presses are missed and the assumed state drifts until the next change that
  saturates (or a press that sets it, like *on*).
- Turning a lamp on from Home Assistant only sends *on*; brightness and colour are sent when you change
  them. *On* and *off* are always sent, even if Home Assistant thinks the lamp is already there, so pressing
  them fixes a lamp that drifted.
- The lamps stay available while the bridge is offline: a command then fails with an error, and the next
  one counts from a saturated end.

## Troubleshooting

| Symptom | What to check |
|---|---|
| Log: `The nRF24 does not answer (SETUP_AW=00…)` or `=FF` | The ESP gets no answer from the radio: wiring (by the silkscreen), a broken trace on the adapter (multimeter, pin by pin), VCC on 5V and not on 3V3. |
| *No bridge found* when adding the integration | The bridge is not added to Home Assistant (step 5 of [Firmware](#firmware)), it is offline, or its firmware lacks the `packages:` of `example.yaml`. |
| Nothing is heard when adding a lamp | Bring the remote closer to the bridge and check its batteries. A remote that already has a lamp is ignored. A remote of another model is not compatible ([protocol](docs/protocol.md)). |
| A lamp does not obey, or only sometimes | Range: screw the antenna on, keep the bridge away from metal, or move it closer. The first command after a while takes longer (see [What to expect](#what-to-expect)). |
| After the remote's *colour cycle* button, the colour in Home Assistant is not the lamp's | Expected now and then: the lamp steps warm, neutral, cool by a position it keeps to itself, not by the colour it shows, so Home Assistant shows its best guess. The next colour change from Home Assistant first goes to an end, so the lamp ends where you ask. The *brightness cycle* button (25, 50, 75, 100 %) is followed exactly. |
| The state in Home Assistant does not match the lamp | Someone used the remote while the bridge or Home Assistant was off, or out of range. *On* and *off* from Home Assistant are always sent. Taking brightness or colour to an end (100 % or the lowest step, warmest, coolest) corrects up to two steps; after a restart of Home Assistant the next change counts from an end. |
| The C3 does not connect to Wi-Fi, or drops | Some SuperMini boards have a weak antenna design: add `output_power: 8.5dB` under `wifi:` in the device. |

## Bridge interface

For anyone building a different bridge:

- Action `esphome.<node>_inspire_send` with `remote` (string, `"A5 5A"`) and `commands` (list of integers,
  sent in order): `0x60` off, `0x61` timer, `0x62` night light, `0x63` brightness cycle, `0x64` colour cycle,
  `0x65` dimmer, `0x66` brighter, `0x69` warmer, `0x6A` cooler, `0x6F` on.
- Event `esphome.inspire_received` for every new press of any remote: `remote` (`"A5 5A"`), `command`
  (decimal, as text) and `held` (`"true"` while a button is held). Home Assistant adds the bridge's
  `device_id`, so each bridge only feeds its own lamps.

## Development

```sh
uv venv && uv pip install -r requirements_test.txt  # Python from .python-version
.venv/bin/python -m pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
```

`custom_components/inspire/logic.py` has no Home Assistant imports and holds the whole assumed-state
logic (the bridge only sends and listens).

The bridge firmware (protocol in [docs/protocol.md](docs/protocol.md)):

```sh
cd esphome/components/inspire/tests && g++ -std=c++17 -I.. test_protocol.cpp -o test_protocol && ./test_protocol < vectors.txt
uv venv .venv-esphome && uv pip install --python .venv-esphome/bin/python -r esphome/requirements.txt
.venv-esphome/bin/esphome compile esphome/tests/bridge-test.yaml  # local component, nothing transmitted
esphome/tests/check-example.sh .venv-esphome/bin/esphome  # a new user's device, from the published release
```

To release:

1. Bump `version` in `custom_components/inspire/manifest.json` and the refs in `esphome/inspire-bridge.yaml` and
   `esphome/example.yaml` (`tests/test_versions.py` checks that they match).
2. Commit, tag `vX.Y.Z` and push both at once: `git push --atomic origin main vX.Y.Z`. The README on `main`
   and the CI already point at that tag.
3. Publish the GitHub release; its notes say whether the firmware must be reinstalled.

## License

MIT
