// Realtime safety: limits, per-cycle step limit, display -> multi-turn goal conversion, link watchdog.
// Display steps are the servo's reading mod 4096; calibrated joints centre on 2048 (log 028).
#pragma once
#include <stdint.h>

struct JointLimit {
  bool known;      // false: no stored range (uncalibrated joint, unset neck servo): the joint only holds
  int16_t lo, hi;  // display steps, lo <= hi
};

inline int32_t rt_mod4096(int32_t v) { return ((v % 4096) + 4096) % 4096; }

// Signed shortest difference goal - present, in [-2048, 2047].
inline int32_t rt_wrap_diff(int32_t goal, int32_t present) {
  return rt_mod4096(goal - present + 2048) - 2048;
}

// At most max_step from present toward goal, the straight (linear) way: a calibrated range never crosses the seam.
inline int16_t step_toward(int32_t goal, int32_t present, int16_t max_step) {
  int32_t d = goal - present;
  if (d > max_step) d = max_step;
  if (d < -max_step) d = -max_step;
  return (int16_t)(present + d);
}

// Clamp a display goal to the joint's range, then to at most max_step from the present reading. Ranges are linear
// (lo <= hi, no seam inside): a range wider than half a turn must not be crossed the short way round.
inline int16_t clamp_goal(int16_t goal, const JointLimit &lim, int16_t present_display, int16_t max_step) {
  if (!lim.known) return present_display;
  int32_t g = goal < lim.lo ? lim.lo : (goal > lim.hi ? lim.hi : goal);
  return step_toward(g, present_display, max_step);
}

// A display goal as a multi-turn goal next to the present multi-turn position (the shorter way round).
inline bool display_to_multiturn(int32_t present_abs, int16_t goal_display, int32_t *out) {
  int32_t d = rt_wrap_diff(goal_display, rt_mod4096(present_abs));
  int32_t g = present_abs + d;
  if (g < -30719 || g > 30719) return false;
  *out = g;
  return true;
}

// Holding: no valid TARGETS frame for more than RT_WATCHDOG_MS (or none yet).
const uint32_t RT_WATCHDOG_MS = 200;

class Watchdog {
 public:
  void frame(uint32_t now_ms) { last_ = now_ms; seen_ = true; }
  bool holding(uint32_t now_ms) const { return !seen_ || now_ms - last_ > RT_WATCHDOG_MS; }

 private:
  uint32_t last_ = 0;
  bool seen_ = false;
};
