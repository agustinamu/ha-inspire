#include "inspire.h"

#include <cctype>
#include <cstdio>
#include <cstring>

#include "esphome/core/application.h"
#include "esphome/core/helpers.h"
#include "esphome/core/log.h"

namespace esphome {
namespace inspire {

static const char *const TAG = "inspire";

// Burst per channel. After a while without commands the lamp only listens now and then: with ~200 ms
// per channel (like the remote) it hears it the first time; afterwards a short burst is enough.
static const int REPEATS = 200;
static const int REPEATS_WHEN_IDLE = 700;
static const uint32_t IDLE_MS = 30000;
static const uint32_t GAP_MS = 300;  // between consecutive commands
// A new press of the remote: a different frame, or the same one after this silence (remotes without
// a counter repeat the identical frame on every tap).
static const uint32_t SILENCE_MS = 300;
static const size_t MAX_QUEUE = 128;

static const char *name_of(uint8_t command) {
  const char *name = inspire_rf::command_name(command);
  return name != nullptr ? name : "unknown";
}

bool parse_remote_id(const std::string &text, uint8_t out[2]) {
  int n = 0, nibble = -1;
  for (char c : text) {
    if (!isxdigit((unsigned char) c)) continue;
    int v = isdigit((unsigned char) c) ? c - '0' : (tolower((unsigned char) c) - 'a' + 10);
    if (nibble < 0) {
      nibble = v;
    } else {
      out[n++] = (uint8_t) (nibble << 4 | v);
      nibble = -1;
      if (n == 2) return true;
    }
  }
  return false;
}

void Inspire::setup() {
  this->counter_ = (uint8_t) random_uint32();  // the lamp only rejects a frame identical to the last one
  if (!this->nrf_begin()) {
    ESP_LOGE(TAG, "The nRF24 does not answer (SETUP_AW=%02X, should be 03): check the wiring, the power supply and the "
                  "capacitor", this->nrf_setup_aw());
    this->mark_failed();
    return;
  }
  this->radio_ok_ = true;
  this->nrf_rx_mode();
  ESP_LOGI(TAG, "nRF24 ready");
}

void Inspire::dump_config() {
  ESP_LOGCONFIG(TAG, "Inspire RF bridge:");
  ESP_LOGCONFIG(TAG, "  Radio: %s", this->radio_ok_ ? "ready" : "NOT ANSWERING");
  ESP_LOGCONFIG(TAG, "  Transmit: %s", YESNO(this->transmit_));
}

void Inspire::loop() {
  if (!this->radio_ok_) return;
  this->listen_();
  if (!this->queue_.empty() && millis() - this->last_sent_ >= GAP_MS) {
    Pending p = this->queue_.front();
    this->queue_.pop_front();
    this->transmit_frame_(p);
    this->last_sent_ = millis();
    this->nrf_rx_mode();
  }
}

void Inspire::send(const std::string &remote, const std::vector<int32_t> &commands) {
  uint8_t id[2];
  if (!parse_remote_id(remote, id)) {
    ESP_LOGW(TAG, "send: remote \"%s\" is not valid (two hexadecimal bytes, like \"A5 5A\")", remote.c_str());
    return;
  }
  for (int32_t c : commands) {
    if (c < 0 || c > 0xFF || inspire_rf::command_name((uint8_t) c) == nullptr) {
      ESP_LOGW(TAG, "send: unknown command %d, nothing sent", (int) c);
      return;
    }
  }
  if (this->queue_.size() + commands.size() > MAX_QUEUE) {
    ESP_LOGW(TAG, "send: queue full, nothing sent");
    return;
  }
  for (int32_t c : commands) this->queue_.push_back({{id[0], id[1]}, (uint8_t) c});
}

void Inspire::transmit_frame_(const Pending &p) {
  const uint8_t *id = p.id;
  inspire_rf::Frame f{};
  f.command = p.command;
  f.id[0] = id[0];
  f.id[1] = id[1];
  f.id[2] = 0xDF;  // short press
  f.id[3] = 0x00;
  f.counter = ++this->counter_;
  f.group = 0x01;  // the lamp ignores it
  uint8_t frame[inspire_rf::FRAME_SIZE];
  inspire_rf::encode(f, frame);
  uint16_t key = (uint16_t) (id[0] << 8 | id[1]);
  auto it = this->last_sent_to_.find(key);
  bool idle = it == this->last_sent_to_.end() || millis() - it->second > IDLE_MS;
  int reps = idle ? REPEATS_WHEN_IDLE : REPEATS;
  if (!this->transmit_) {
    ESP_LOGI(TAG, "(not transmitting) %02X %02X %s counter %02X x%d", id[0], id[1], name_of(p.command), f.counter,
             reps);
  } else {
    uint32_t t0 = millis();
    int ok = this->nrf_transmit(frame, reps);
    ESP_LOGD(TAG, "%02X %02X %s counter %02X: %d/%d frames in %u ms", id[0], id[1], name_of(p.command), f.counter, ok,
             3 * reps, (unsigned) (millis() - t0));
  }
  this->last_sent_to_[key] = millis();
}

void Inspire::listen_() {
  uint8_t buf[inspire_rf::FRAME_SIZE];
  for (int n = 0; n < 3 && this->nrf_receive(buf); n++) {
    inspire_rf::Frame f;
    if (inspire_rf::decode(buf, &f)) this->handle_(f);
  }
}

void Inspire::handle_(const inspire_rf::Frame &f) {
  uint8_t key[6] = {f.id[0], f.id[1], f.id[2], f.id[3], f.command, f.counter};
  uint32_t now = millis();
  bool fresh = memcmp(key, this->last_key_, 6) != 0 || now - this->last_heard_ > SILENCE_MS;
  this->last_heard_ = now;
  if (!fresh) return;
  memcpy(this->last_key_, key, 6);

  bool held = f.id[3] == 0x80;
  ESP_LOGI(TAG, "Remote %02X %02X: %s%s (counter %02X) · ID %02X %02X %02X %02X group %02X", f.id[0], f.id[1],
           name_of(f.command), held ? " held" : "", f.counter, f.id[0], f.id[1], f.id[2], f.id[3], f.group);
  char remote[8];
  snprintf(remote, sizeof(remote), "%02X %02X", f.id[0], f.id[1]);
  this->received_.call(std::string(remote), (int) f.command, held);
}

}  // namespace inspire
}  // namespace esphome
