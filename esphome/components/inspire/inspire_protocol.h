#pragma once
// Radio protocol of the Inspire lamp remotes (white remote, PL51WT020 chip).
// Plain C++, no ESPHome or Arduino: it builds the same on the ESP32 and on a PC (tests).
//
// On air (1 Mbps, channels 74/50/26, GFSK compatible with the nRF24L01+ without its CRC):
//   preamble | address 46 21 79 BD AA | 104 payload bits
// Payload:
//   10000 | 10 bytes, each LSB first | CRC-16 | 000
//   bytes: [command][00][05][ID 4B][counter][group][sum]
//   sum = bytes 0..7 & 0xFF (the group is not included)
//   CRC-16/CCITT: poly 0x1021, MSB first, init 0xFFFF, xorout 0xB7E3, over the 40 address bits
//   and the 85 bits before the CRC.
// The lamp ignores a frame identical to the last one it received (it does not require an
// increasing counter) and the group byte. More in docs/protocol.md.

#include <cstdint>
#include <cstring>

namespace inspire_rf {

// Address as it goes on air (most significant byte first).
static constexpr uint8_t ADDRESS[5] = {0x46, 0x21, 0x79, 0xBD, 0xAA};
static constexpr uint8_t CHANNELS[3] = {74, 50, 26};
static constexpr int FRAME_SIZE = 13;

enum Command : uint8_t {
  OFF = 0x60,
  TIMER = 0x61,             // off after 30 min (the lamp blinks when it gets it)
  NIGHT_LIGHT = 0x62,       // moon button
  BRIGHTNESS_CYCLE = 0x63,  // 25/50/75/100 %
  COLOR_CYCLE = 0x64,       // cool / neutral / warm
  DIMMER = 0x65,
  BRIGHTER = 0x66,
  WARMER = 0x69,
  COOLER = 0x6A,
  ON = 0x6F,
};

struct Frame {
  uint8_t command;
  uint8_t id[4];  // 2 bytes of the remote + DF 00 (short press) or DF 80 (held)
  uint8_t counter;
  uint8_t group;
};

// Name of a command, or nullptr if it is not one.
inline const char *command_name(uint8_t command) {
  switch (command) {
    case OFF: return "off";
    case TIMER: return "timer";
    case NIGHT_LIGHT: return "night_light";
    case BRIGHTNESS_CYCLE: return "brightness_cycle";
    case COLOR_CYCLE: return "color_cycle";
    case DIMMER: return "dimmer";
    case BRIGHTER: return "brighter";
    case WARMER: return "warmer";
    case COOLER: return "cooler";
    case ON: return "on";
    default: return nullptr;
  }
}

namespace detail {

inline int get_bit(const uint8_t *f, int i) { return (f[i / 8] >> (7 - i % 8)) & 1; }

inline void set_bit(uint8_t *f, int i, int b) {
  if (b) f[i / 8] |= 0x80 >> (i % 8);
}

// CRC over the address and the first 85 payload bits.
inline uint16_t crc(const uint8_t *f) {
  uint16_t r = 0xFFFF;
  auto feed = [&r](int b) {
    int fb = ((r >> 15) & 1) ^ b;
    r <<= 1;
    if (fb) r ^= 0x1021;
  };
  for (int i = 0; i < 40; i++) feed(get_bit(ADDRESS, i));
  for (int i = 0; i < 85; i++) feed(get_bit(f, i));
  return r ^ 0xB7E3;
}

inline void logical_bytes(const Frame &c, uint8_t q[10]) {
  q[0] = c.command;
  q[1] = 0x00;
  q[2] = 0x05;
  memcpy(q + 3, c.id, 4);
  q[7] = c.counter;
  q[8] = c.group;
  q[9] = 0;
  for (int i = 0; i < 8; i++) q[9] += q[i];
}

}  // namespace detail

// The 13 bytes that go on air after the address.
inline void encode(const Frame &c, uint8_t out[FRAME_SIZE]) {
  uint8_t q[10];
  detail::logical_bytes(c, q);
  memset(out, 0, FRAME_SIZE);
  detail::set_bit(out, 0, 1);  // 10000
  for (int j = 0; j < 10; j++)
    for (int b = 0; b < 8; b++) detail::set_bit(out, 5 + 8 * j + b, (q[j] >> b) & 1);
  uint16_t r = detail::crc(out);
  for (int i = 0; i < 16; i++) detail::set_bit(out, 85 + i, (r >> (15 - i)) & 1);
}

// Checks a received frame (13 bytes after the address) and extracts its fields. false if it is not
// a valid Inspire frame: the nRF24 receives without its own CRC, so noise and flipped bits get in.
inline bool decode(const uint8_t in[FRAME_SIZE], Frame *c) {
  using detail::get_bit;
  if (get_bit(in, 0) != 1 || get_bit(in, 1) || get_bit(in, 2) || get_bit(in, 3) || get_bit(in, 4)) return false;
  uint16_t r = 0;
  for (int i = 85; i < 101; i++) r = (r << 1) | get_bit(in, i);
  if (r != detail::crc(in)) return false;
  uint8_t q[10] = {0};
  for (int j = 0; j < 10; j++)
    for (int b = 0; b < 8; b++) q[j] |= get_bit(in, 5 + 8 * j + b) << b;
  uint8_t sum = 0;
  for (int i = 0; i < 8; i++) sum += q[i];
  if (q[1] != 0x00 || q[2] != 0x05 || sum != q[9]) return false;
  c->command = q[0];
  memcpy(c->id, q + 3, 4);
  c->counter = q[7];
  c->group = q[8];
  return true;
}

}  // namespace inspire_rf
