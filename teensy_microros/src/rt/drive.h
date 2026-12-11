// Wheels for the realtime loop: differential-drive kinematics, per-wheel speed PI, the ultrasonic stop rule and
// which sensors to fire. Pure functions, host-tested (tests/host_tests.cpp).
#pragma once
#include <math.h>
#include <stdint.h>

#include "frames.h"

const uint16_t STOP_CM = 15;
// The speed caps (gears, log 077). The 36GP-555 motors (160 rpm at 12 V, ~555 mm/s free on the 33.15 mm wheels)
// top out near 200 mm/s at 40 % duty, so the speed loop was saturating below the old 300 mm/s target: the duty cap
// is now 0.95 and gear 3 asks for 450 mm/s.
const float DRIVE_MAX_DUTY = 0.95f;
const int16_t DRIVE_V_MAX = 450, DRIVE_W_MAX = 1600;       // mm/s, mrad/s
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

// The stop line grows with speed: STOP_CM plus 0.3 s of travel (15 cm creeping, 24 cm at 300 mm/s, 28.5 at 450).
inline bool inside_stop_line(uint16_t cm, int16_t v_mm_s) {
  uint32_t speed = (uint32_t)(v_mm_s < 0 ? -(int32_t)v_mm_s : v_mm_s);
  return 100u * cm <= 100u * STOP_CM + 3u * speed;
}

// Sensors FL, FR, BL, BR. A reading inside the stop line in the direction of travel stops that direction, however
// old it is: only a fresh reading further away clears it. A stale reading (older than SONAR_FRESH_MS) is not
// trusted as clear either: the speed is capped to a creep.
inline int16_t stop_rule(int16_t v_mm_s, const uint16_t sonar_cm[4], const uint32_t age_ms[4], uint8_t *flags) {
  if (v_mm_s == 0) return 0;
  int a = v_mm_s > 0 ? 0 : 2;
  bool stale = false;
  for (int k = a; k < a + 2; k++) {
    if (sonar_cm[k] != 0xFFFF && inside_stop_line(sonar_cm[k], v_mm_s)) {
      *flags |= v_mm_s > 0 ? SF_STOP_FRONT : SF_STOP_BACK;
      return 0;
    }
    if (age_ms[k] > SONAR_FRESH_MS) stale = true;
  }
  if (stale) {
    if (v_mm_s > STALE_CAP_MM_S) return STALE_CAP_MM_S;
    if (v_mm_s < -STALE_CAP_MM_S) return -STALE_CAP_MM_S;
  }
  return v_mm_s;
}

// The stop rule's view of one sensor. ok: an echo (cm_now) read at read_at_ms; far: fired, nothing in range;
// neither: silent. A silent sensor keeps its last reading, stale, so a close obstacle is never forgotten.
inline void sonar_track(bool ok, bool far, uint16_t cm_now, uint32_t read_at_ms, uint32_t now_ms, uint16_t *last_cm,
                        uint32_t *age_ms) {
  if (ok) {
    *last_cm = cm_now;
    *age_ms = now_ms - read_at_ms;
  } else if (far) {
    *last_cm = 0xFFFF;
    *age_ms = now_ms - read_at_ms;
  } else {
    *age_ms = 100000;
  }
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

inline bool heartbeat_expired(uint32_t now_us, uint32_t last_us, uint32_t limit_us) {
  return (uint32_t)(now_us - last_us) > limit_us;
}

// ---- one realtime tick of the wheels (phase 4 review: the whole step, pure and host-tested) ----

const float WHEEL_PLAUSIBLE_MM_S = 1500.0f;  // faster than this over one tick: an encoder reset, not motion
const uint32_t TRIP_MS = 200;                 // duty at the cap this long while the wheel does not follow: trip
const float TRIP_SPEED_MM_S = 20.0f;

struct DriveConfig {
  float radius_mm, track_mm, max_duty;
  int16_t v_max, w_max, v_step, w_step;       // mm/s, mrad/s, per tick
  int8_t dir[2];                              // +1/-1 per wheel: encoder counts to forward (the motor's sign is the caller's)
};

struct DriveInputs {
  bool holding, tf_drive;
  uint32_t counts_per_rev;                    // 0: no DRIVE CAL
  int16_t cmd_v, cmd_w;
  int32_t enc[2];
  uint32_t now_us;
  uint16_t sonar_cm[4];
  uint32_t sonar_age_ms[4];
};

struct DriveLoop {
  int16_t v = 0, w = 0;                       // ramped command
  int32_t prev[2] = {0, 0};
  uint32_t prev_us = 0;
  bool primed = false;
  bool tripped = false;                       // latched until restart() (RT RESUME / a new realtime session)
  bool stopped = false;                       // MOTOR STOP during realtime, latched the same way
  uint32_t stuck_ms[2] = {0, 0};
  SpeedPI pi[2] = {{0.002f, 0.02f, 0.0f, 0.4f}, {0.002f, 0.02f, 0.0f, 0.4f}};
  float duty[2] = {0.0f, 0.0f};

  void off() {
    v = w = 0;
    duty[0] = duty[1] = 0.0f;
    pi[0].reset();
    pi[1].reset();
    stuck_ms[0] = stuck_ms[1] = 0;
  }
  void restart() {
    off();
    primed = tripped = stopped = false;
  }
};

// Returns true when the bridges may be enabled (duty in L.duty). Speeds come from the measured tick time; a tick
// after a stall (> 0.1 s) or an impossible encoder jump gives no measurement (the last duty is kept, nothing
// integrates). Not allowed (holding, no TF_DRIVE, no DRIVE CAL, tripped, stopped): off at once, no coasting ramp.
inline bool drive_step(DriveLoop &L, const DriveConfig &c, const DriveInputs &in, uint8_t *flags, uint8_t *flags2) {
  float dt = (uint32_t)(in.now_us - L.prev_us) / 1e6f;
  bool dt_ok = L.primed && dt > 0.002f && dt <= 0.1f;
  float meas[2] = {0.0f, 0.0f};
  bool valid[2] = {false, false};
  for (int k = 0; k < 2; k++) {
    if (!dt_ok || in.counts_per_rev == 0) continue;
    float m = c.dir[k] * wheel_mm_s(in.enc[k] - L.prev[k], (float)in.counts_per_rev, c.radius_mm, dt);
    if (fabsf(m) <= WHEEL_PLAUSIBLE_MM_S) {
      meas[k] = m;
      valid[k] = true;
    }
  }
  L.prev[0] = in.enc[0];
  L.prev[1] = in.enc[1];
  L.prev_us = in.now_us;
  L.primed = true;
  *flags = 0;
  *flags2 = 0;
  if (in.holding || !in.tf_drive || in.counts_per_rev == 0 || L.tripped || L.stopped) {
    L.off();
    *flags2 = (L.tripped ? DF_FAULT : 0) | (L.stopped ? DF_STOPPED : 0);
    return false;
  }
  int16_t cv = in.cmd_v > c.v_max ? c.v_max : (in.cmd_v < -c.v_max ? -c.v_max : in.cmd_v);
  int16_t cw = in.cmd_w > c.w_max ? c.w_max : (in.cmd_w < -c.w_max ? -c.w_max : in.cmd_w);
  L.v = ramp(L.v, cv, c.v_step);
  L.w = ramp(L.w, cw, c.w_step);
  int16_t v = stop_rule(L.v, in.sonar_cm, in.sonar_age_ms, flags);
  if (*flags & (SF_STOP_FRONT | SF_STOP_BACK)) L.v = v;   // don't keep pushing against it
  float target[2];
  diff_drive(v, L.w, c.track_mm, &target[0], &target[1]);
  for (int k = 0; k < 2; k++) {
    L.pi[k].max_duty = c.max_duty;
    if (target[k] == 0.0f) {
      L.pi[k].reset();
      L.duty[k] = 0.0f;
      L.stuck_ms[k] = 0;
      continue;
    }
    if (!valid[k]) continue;
    L.duty[k] = L.pi[k].step(target[k], meas[k], dt);
    bool stuck = fabsf(L.duty[k]) >= c.max_duty * 0.99f &&
                 (fabsf(meas[k]) < TRIP_SPEED_MM_S || meas[k] * target[k] < 0.0f);
    L.stuck_ms[k] = stuck ? L.stuck_ms[k] + (uint32_t)(dt * 1000.0f + 0.5f) : 0;
    if (L.stuck_ms[k] > TRIP_MS) L.tripped = true;
  }
  if (L.tripped) {
    L.off();
    *flags2 = DF_FAULT;
    return false;
  }
  return true;
}
