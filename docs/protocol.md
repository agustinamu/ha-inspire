# Inspire remote protocol

The white 2.4 GHz remote of Inspire lamps (PL51WT020 chip). Worked out by sniffing the remote with an
nRF24L01+; implemented in [`esphome/components/inspire/inspire_protocol.h`](../esphome/components/inspire/inspire_protocol.h)
and checked against frames from real remotes (test vectors in `tests/vectors.txt` next to it).

## Radio

GFSK at 1 Mbps on channels 2474, 2450 and 2426 MHz (nRF24 channels 74, 50 and 26), address
`46 21 79 BD AA`, without the nRF24's own CRC. After the address, 104 bits:

![Frame: preamble, address, and a 104-bit payload made of the bits 10000, ten bytes, a CRC-16 and the bits 000](frame.svg)

The same, as text:

```
10000 | 10 bytes, each LSB first | CRC-16 | 000
        [command][00][05][ID 4 bytes][counter][group][sum]
```

- **Commands**: off 60, off in 30 min 61, night light 62, brightness cycle 63, colour cycle 64,
  dimmer 65, brighter 66, warmer 69, cooler 6A, on 6F. None of them is absolute.
- **ID**: 2 bytes of the remote plus `DF 00` (short press) or `DF 80` (held: a new frame every 200 ms,
  with the counter + 1).
- **Sum**: bytes 0 to 7, modulo 256 (the group is not included). The lamp ignores the group byte.
- **CRC-16/CCITT**: polynomial 0x1021, MSB first, init 0xFFFF, xorout 0xB7E3, over the 40 address bits
  and the 85 bits before the CRC.

## Behaviour

- The lamp ignores a frame identical to the last one it received; it does not require an increasing
  counter.
- The remote repeats each press for ~200 ms on each channel. The lamp transmits nothing.
- After some idle time the lamp only listens now and then: the first command needs a longer burst.
  The bridge sends 700 frames per channel instead of 200 when it has sent nothing to that remote
  for 30 seconds.
- Brightness has 8 steps and colour temperature 10. From night light, *brighter* goes to the lowest
  step. With the lamp off, the night-light button does nothing.
- *Brightness cycle* goes to the next of 25, 50, 75 and 100 % that is at least two steps up (from
  100 % back to 25 %, from night light to 50 %). *Colour cycle* steps warm, neutral, cool by a
  position the lamp keeps, whatever colour it shows: from the same colour it can go to either of
  the other two.

Assuming every remote of this kind uses the same address is a guess: if yours is never heard when
pairing, it is not compatible.
