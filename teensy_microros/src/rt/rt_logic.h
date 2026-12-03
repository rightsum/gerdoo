// Per-tick torque decisions and hold goals for one servo group (right arm, left arm, neck). Host-tested.
//   - holding (watchdog) or a keep bit: change nothing, hold the captured pose;
//   - the host asks for torque: on, and the host now owns the group;
//   - the host does not ask: off, unless the group was torqued before the host ever owned it (console torque):
//     then it is held, never dropped.
#pragma once
#include <stdint.h>

#include "safety.h"

struct GroupState {
  bool applied;      // torque on now
  bool host_owned;   // the host has asked for this group's torque during this realtime session
  bool held;         // last tick used the hold pose
};

struct GroupStep {
  bool torque;       // torque wanted this tick
  bool use_hold;     // goals = the captured hold pose
  bool capture;      // capture the hold pose now (hold just started, or torque just came on)
};

inline GroupStep decide_group(GroupState &g, bool req, bool keep, bool holding) {
  GroupStep s{g.applied, false, false};
  if (holding || keep) {
    s.use_hold = true;
  } else if (req) {
    s.torque = true;
    g.host_owned = true;
  } else if (g.applied && !g.host_owned) {
    s.use_hold = true;
  } else {
    s.torque = false;
  }
  s.capture = (s.use_hold && !g.held) || (s.torque && !g.applied);
  g.held = s.use_hold;
  g.applied = s.torque;
  return s;
}

// The hold pose from the last good reading of each servo (positions are only updated on a good reply).
inline void capture_hold(const int32_t *pos_abs, int16_t *hold, int first, int n) {
  for (int i = first; i < first + n; i++) hold[i] = (int16_t)rt_mod4096(pos_abs[i]);
}

// A hold goal is approached like any other goal: inside the range (if known) and at most max_step a tick.
inline int16_t hold_goal(int16_t hold, const JointLimit &lim, int16_t present_display, int16_t max_step) {
  int32_t g = hold;
  if (lim.known) g = g < lim.lo ? lim.lo : (g > lim.hi ? lim.hi : g);
  return step_toward(g, present_display, max_step);
}
