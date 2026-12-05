#pragma once

#include <deque>
#include <map>
#include <string>
#include <vector>

#include "esphome/core/automation.h"
#include "esphome/core/component.h"
#include "esphome/core/helpers.h"
#include "inspire_protocol.h"
#include "nrf24.h"

namespace esphome {
namespace inspire {

// Remote ID ("A5 5A", "A55A" or "A5 5A DF 00"): its first two bytes. false if there are not two.
bool parse_remote_id(const std::string &text, uint8_t out[2]);

// Radio bridge for the Home Assistant integration Inspire RF: Home Assistant sends commands with
// send() (queued and transmitted here) and hears the remotes through on_received. The lamps and
// their assumed state live in the integration.
class Inspire : public Component, public Nrf24 {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::DATA; }

  void set_transmit(bool t) { this->transmit_ = t; }

  // Queues commands for the remote `remote` ("A5 5A"). Nothing is queued if any of them is unknown.
  void send(const std::string &remote, const std::vector<int32_t> &commands);
  // Every new press heard: remote ("A5 5A"), command and whether it is held.
  void add_on_received(std::function<void(std::string, int, bool)> &&f) { this->received_.add(std::move(f)); }

 protected:
  struct Pending {
    uint8_t id[2];
    uint8_t command;
  };
  void listen_();
  void handle_(const inspire_rf::Frame &f);
  void transmit_frame_(const Pending &p);

  bool transmit_{true};
  bool radio_ok_{false};
  std::deque<Pending> queue_;
  uint32_t last_sent_{0};
  uint8_t counter_{0};
  std::map<uint16_t, uint32_t> last_sent_to_;  // per remote: a long burst if the lamp is idle
  CallbackManager<void(std::string, int, bool)> received_;
  // The remote repeats each press dozens of times: only new presses are reported.
  uint8_t last_key_[6]{};
  uint32_t last_heard_{0};
};

class ReceivedTrigger : public Trigger<std::string, int, bool> {
 public:
  explicit ReceivedTrigger(Inspire *parent) {
    parent->add_on_received(
        [this](std::string remote, int command, bool held) { this->trigger(remote, command, held); });
  }
};

}  // namespace inspire
}  // namespace esphome
