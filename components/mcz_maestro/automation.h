#pragma once

#include <string>

#include "esphome/core/automation.h"
#include "mcz_maestro.h"

namespace esphome::mcz_maestro {

/// on_frame: every frame received from the mainboard, with the command it answers.
class MczFrameTrigger : public Trigger<std::string, std::string> {
 public:
  explicit MczFrameTrigger(MczMaestro *parent) {
    parent->add_on_frame_callback(
        [this](const std::string &frame, const std::string &command) { this->trigger(frame, command); });
  }
};

/// mcz_maestro.send_command: queue a command. With checked: true (default) it goes
/// through the checks of the Home Assistant bridge (one frame, protected commands only in
/// technician mode, start-up guard).
template<typename... Ts> class MczSendCommandAction : public Action<Ts...>, public Parented<MczMaestro> {
 public:
  TEMPLATABLE_VALUE(std::string, command)
  void set_checked(bool checked) { this->checked_ = checked; }

  void play(const Ts &...x) override {
    std::string command = this->command_.value(x...);
    if (this->checked_) {
      this->parent_->send_bridge_command(command);
    } else {
      this->parent_->send_command(command);
    }
  }

 protected:
  bool checked_{true};
};

/// mcz_maestro.technician_mode: turn the technician mode on or off.
template<typename... Ts> class MczTechnicianModeAction : public Action<Ts...>, public Parented<MczMaestro> {
 public:
  TEMPLATABLE_VALUE(bool, state)

  void play(const Ts &...x) override { this->parent_->set_technician_mode(this->state_.value(x...)); }
};

}  // namespace esphome::mcz_maestro
