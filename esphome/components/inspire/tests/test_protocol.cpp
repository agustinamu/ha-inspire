// PC tests: g++ -std=c++17 -I.. test_protocol.cpp && ./a.out < vectors.txt
// Each vector: encode() must give the frame, decode() its fields, and a flipped bit is rejected.
#include "inspire_protocol.h"
#include <cstdio>
#include <iostream>
#include <sstream>
#include <string>
using namespace inspire_rf;

int main() {
  std::string line;
  int n = 0, failures = 0;
  while (std::getline(std::cin, line)) {
    if (line.empty() || line[0] == '#') continue;
    std::istringstream ss(line);
    unsigned v[7];
    std::string hex;
    for (auto &x : v) ss >> std::hex >> x;
    ss >> hex;
    Frame c{(uint8_t) v[0], {(uint8_t) v[1], (uint8_t) v[2], (uint8_t) v[3], (uint8_t) v[4]}, (uint8_t) v[5], (uint8_t) v[6]};
    uint8_t expected[FRAME_SIZE], e[FRAME_SIZE];
    for (int i = 0; i < FRAME_SIZE; i++) expected[i] = std::stoi(hex.substr(2 * i, 2), nullptr, 16);
    encode(c, e);
    if (memcmp(e, expected, FRAME_SIZE) != 0) {
      printf("encode differs: %s\n", line.c_str());
      failures++;
    }
    Frame d;
    if (!decode(expected, &d) || d.command != c.command || memcmp(d.id, c.id, 4) || d.counter != c.counter ||
        d.group != c.group) {
      printf("decode differs: %s\n", line.c_str());
      failures++;
    }
    for (int i = 0; i < 101; i++) {
      uint8_t m[FRAME_SIZE];
      memcpy(m, expected, FRAME_SIZE);
      m[i / 8] ^= 0x80 >> (i % 8);
      if (decode(m, &d)) {
        printf("accepts bit %d flipped: %s\n", i, line.c_str());
        failures++;
      }
    }
    n++;
  }
  printf("%s: %d vectors, %d failures\n", failures || !n ? "FAIL" : "OK", n, failures);
  return failures != 0 || n == 0;
}
