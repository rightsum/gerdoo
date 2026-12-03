// Wheels for the realtime loop: differential-drive kinematics, per-wheel speed PI, the ultrasonic stop rule and
// which sensors to fire. Pure functions, host-tested (tests/host_tests.cpp).
#pragma once
#include <stdint.h>

#include "frames.h"

const uint16_t STOP_CM = 15;
const uint32_t SONAR_FRESH_MS = 150;
const int16_t STALE_CAP_MM_S = 50;

// v in mm/s, w in mrad/s (counter-clockwise positive) -> left and right wheel speeds in mm/s.
inline void diff_drive(int16_t v_mm_s, int16_t w_mrad_s, float track_mm, float *vl, float *vr) {
  float d = (w_mrad_s / 1000.0f) * track_mm / 2.0f;
  *vl = v_mm_s - d;
  *vr = v_mm_s + d;
}

inline float wheel_mm_s(int32_t dcounts, float counts_per_rev, float radius_mm, float dt_s) {
  if (counts_per_rev <= 0 || dt_s <= 0) return 0.0f;
  return dcounts / counts_per_rev * 2.0f * 3.14159265f * radius_mm / dt_s;
}

// Duty (-max..max) from wheel speed error; integrator clamped; a zero target resets and outputs 0.
struct SpeedPI {
  float kp, ki, i, max_duty;

  void reset() { i = 0.0f; }

  float step(float target, float measured, float dt) {
    if (target == 0.0f) { reset(); return 0.0f; }
    float err = target - measured;
    i += ki * err * dt;
    if (i > max_duty) i = max_duty;
    if (i < -max_duty) i = -max_duty;
    float out = kp * err + i;
    return out > max_duty ? max_duty : (out < -max_duty ? -max_duty : out);
  }
};

// Sensors FL, FR, BL, BR. A fresh reading at or under STOP_CM in the direction of travel stops that direction;
// a stale reading (older than SONAR_FRESH_MS) is not trusted as clear: the speed is capped to a creep.
inline int16_t stop_rule(int16_t v_mm_s, const uint16_t sonar_cm[4], const uint32_t age_ms[4], uint8_t *flags) {
  if (v_mm_s == 0) return 0;
  int a = v_mm_s > 0 ? 0 : 2;
  bool stale = false;
  for (int k = a; k < a + 2; k++) {
    if (age_ms[k] > SONAR_FRESH_MS) { stale = true; continue; }
    if (sonar_cm[k] != 0xFFFF && sonar_cm[k] <= STOP_CM) {
      *flags |= v_mm_s > 0 ? SF_STOP_FRONT : SF_STOP_BACK;
      return 0;
    }
  }
  if (stale) {
    if (v_mm_s > STALE_CAP_MM_S) return STALE_CAP_MM_S;
    if (v_mm_s < -STALE_CAP_MM_S) return -STALE_CAP_MM_S;
  }
  return v_mm_s;
}

// Which sensors to fire (bit 0 FL, 1 FR, 2 BL, 3 BR): the pair facing the travel direction doubles its rate.
inline uint8_t sonar_mask(int16_t v_mm_s, int16_t w_mrad_s) {
  (void)w_mrad_s;
  if (v_mm_s > 0) return 0b0011;
  if (v_mm_s < 0) return 0b1100;
  return 0b1111;
}

inline int16_t ramp(int16_t current, int16_t target, int16_t max_step) {
  if (target > current) return (int16_t)(target - current > max_step ? current + max_step : target);
  return (int16_t)(current - target > max_step ? current - max_step : target);
}
