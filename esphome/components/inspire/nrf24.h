#pragma once
// Minimal nRF24L01(+) driver for Inspire frames: no auto-ack and no chip CRC, 1 Mbps, 5-byte address,
// fixed 13-byte payload, PA at maximum. It does not use the RF24 library (it does not build in
// ESPHome 2026.11).

#include "esphome/components/spi/spi.h"
#include "esphome/core/application.h"
#include "esphome/core/hal.h"
#include "inspire_protocol.h"

namespace esphome {
namespace inspire {

class Nrf24 : public spi::SPIDevice<spi::BIT_ORDER_MSB_FIRST, spi::CLOCK_POLARITY_LOW, spi::CLOCK_PHASE_LEADING,
                                    spi::DATA_RATE_8MHZ> {
 public:
  void set_ce_pin(GPIOPin *pin) { this->ce_ = pin; }

  // Sets the chip up. false if it does not answer (wiring, power or capacitor).
  bool nrf_begin() {
    this->spi_setup();
    this->ce_->setup();
    this->ce_->digital_write(false);
    this->reg_write_(0x03, 0x03);  // SETUP_AW: 5 bytes
    this->setup_aw_ = this->reg_read_(0x03);
    if (this->setup_aw_ != 0x03) return false;
    this->reg_write_(0x00, 0x00);  // CONFIG: powered down while configuring
    this->reg_write_(0x01, 0x00);  // EN_AA: no auto-ack
    this->reg_write_(0x02, 0x01);  // EN_RXADDR: pipe 0
    this->reg_write_(0x04, 0x00);  // SETUP_RETR: no retries
    this->reg_write_(0x06, 0x07);  // RF_SETUP: 1 Mbps, 0 dBm, LNA
    this->reg_write_(0x11, inspire_rf::FRAME_SIZE);  // RX_PW_P0
    this->reg_write_(0x1C, 0x00);  // DYNPD
    this->reg_write_(0x1D, 0x00);  // FEATURE
    // The nRF24 sends the register's most significant byte first and is written least significant
    // byte first: the address goes reversed.
    uint8_t addr[5];
    for (int i = 0; i < 5; i++) addr[i] = inspire_rf::ADDRESS[4 - i];
    this->reg_write_(0x0A, addr, 5);  // RX_ADDR_P0
    this->reg_write_(0x10, addr, 5);  // TX_ADDR
    this->cmd_(0xE1);                 // FLUSH_TX
    this->cmd_(0xE2);                 // FLUSH_RX
    this->reg_write_(0x07, 0x70);     // STATUS: clear
    this->reg_write_(0x00, 0x02);     // CONFIG: PWR_UP, TX, no CRC
    delay(5);                         // oscillator start-up
    this->in_rx_ = false;
    return true;
  }

  // Sends the frame `reps` times on each channel. Returns how many went out (TX_DS).
  int nrf_transmit(const uint8_t frame[inspire_rf::FRAME_SIZE], int reps) {
    this->nrf_tx_mode();
    int ok = 0;
    for (uint8_t channel : inspire_rf::CHANNELS) {
      this->reg_write_(0x05, channel);  // RF_CH
      for (int i = 0; i < reps; i++) {
        this->enable();
        this->transfer_byte(0xA0);  // W_TX_PAYLOAD
        for (int k = 0; k < inspire_rf::FRAME_SIZE; k++) this->transfer_byte(frame[k]);
        this->disable();
        this->ce_->digital_write(true);
        delayMicroseconds(15);
        this->ce_->digital_write(false);
        uint32_t t0 = micros();
        while (!(this->status_reg_() & 0x20) && micros() - t0 < 2000) {
        }
        if (this->status_reg_() & 0x20) ok++;
        this->reg_write_(0x07, 0x70);
      }
      App.feed_wdt();
    }
    this->cmd_(0xE1);  // FLUSH_TX in case one did not go out
    return ok;
  }

  // Receive on the remote's channel (74).
  void nrf_rx_mode() {
    if (this->in_rx_) return;
    this->ce_->digital_write(false);
    this->reg_write_(0x00, 0x03);  // CONFIG: PWR_UP, RX, no CRC
    this->reg_write_(0x05, inspire_rf::CHANNELS[0]);
    this->cmd_(0xE2);
    this->reg_write_(0x07, 0x70);
    delayMicroseconds(150);
    this->ce_->digital_write(true);
    this->in_rx_ = true;
  }

  void nrf_tx_mode() {
    if (!this->in_rx_) return;
    this->ce_->digital_write(false);
    this->reg_write_(0x00, 0x02);  // CONFIG: PWR_UP, TX
    delayMicroseconds(150);
    this->in_rx_ = false;
  }

  // SETUP_AW as read at start-up: 03 if it answers; 00 or FF is usually wiring or power.
  uint8_t nrf_setup_aw() const { return this->setup_aw_; }

  // Takes a frame from the receive FIFO. false if it is empty.
  bool nrf_receive(uint8_t frame[inspire_rf::FRAME_SIZE]) {
    if (!this->in_rx_ || (this->reg_read_(0x17) & 0x01)) return false;  // FIFO_STATUS.RX_EMPTY
    this->enable();
    this->transfer_byte(0x61);  // R_RX_PAYLOAD
    for (int k = 0; k < inspire_rf::FRAME_SIZE; k++) frame[k] = this->transfer_byte(0xFF);
    this->disable();
    this->reg_write_(0x07, 0x40);  // STATUS: clear RX_DR
    return true;
  }

 protected:
  void reg_write_(uint8_t reg, uint8_t v) { this->reg_write_(reg, &v, 1); }
  void reg_write_(uint8_t reg, const uint8_t *v, int n) {
    this->enable();
    this->transfer_byte(0x20 | reg);
    for (int i = 0; i < n; i++) this->transfer_byte(v[i]);
    this->disable();
  }
  uint8_t reg_read_(uint8_t reg) {
    this->enable();
    this->transfer_byte(reg);
    uint8_t v = this->transfer_byte(0xFF);
    this->disable();
    return v;
  }
  void cmd_(uint8_t cmd) {
    this->enable();
    this->transfer_byte(cmd);
    this->disable();
  }
  uint8_t status_reg_() {
    this->enable();
    uint8_t s = this->transfer_byte(0xFF);  // NOP returns STATUS
    this->disable();
    return s;
  }

  GPIOPin *ce_{nullptr};
  bool in_rx_{false};
  uint8_t setup_aw_{0};
};

}  // namespace inspire
}  // namespace esphome
