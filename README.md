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

```
 Home Assistant                    ESP32 + nRF24 (ESPHome)              lamp
 ┌─────────────────────────┐ action ┌──────────────────┐   2.4 GHz   ┌────────┐
 │ Inspire RF integration  │ ─────▶ │ inspire_send     │ ──────────▶ │  lamp  │
 │ lamps, assumed state    │ ◀───── │ inspire_received │ ◀────────── │ remote │
 └─────────────────────────┘ event  └──────────────────┘             └────────┘
```

- The remote has no absolute commands: only on, off, brighter, dimmer, warmer, cooler, night light and a
  30-minute timer. The lamp never reports its state.
- The integration keeps an **assumed state** per lamp (8 brightness steps, 10 colour-temperature steps)
  and turns a target ("50 %, 2700 K") into the right number of steps. When it does not know where an axis
  is (after a restart, or after the remote's *cycle* buttons), the next change first goes to the nearest
  end and counts from there.
- Every press of the original remote is heard by the bridge and applied to the assumed state, so the light
  in Home Assistant follows the remote.

## Requirements

- Home Assistant 2025.3 or newer.
- The bridge: an ESP32-C3 SuperMini and an nRF24L01+PA+LNA module with its 3.3 V regulator adapter
  (HW-200 or similar). Wiring, ESPHome configuration and the radio protocol are documented in
  [esphome_devices/devices/inspire](https://github.com/agustinamu/esphome_devices/tree/develop/devices/inspire)
  (in Spanish). The bridge is `package.yaml` plus `puente.yaml` from there.

  ![Bridge wiring: ESP32-C3 SuperMini to the HW-200 nRF24 adapter](docs/wiring.svg)
- No extra permission: leave **Allow the device to perform Home Assistant actions** off in the bridge's
  ESPHome integration. Its `esphome.*` events reach Home Assistant without it, and the bridge does not need
  to call any action.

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
logic; it mirrors `inspire_estado.h` of the ESPHome component.

## License

MIT
