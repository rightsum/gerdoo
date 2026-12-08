// Realtime link payloads (little-endian), mirrored by teleop/teleopd/teleopd/teensy_proto.py.
// TARGETS (host -> Teensy, 54 B) and STATE (Teensy -> host, 95 B). Servo order: RT_SERVO_IDS.
#pragma once
#include <stddef.h>
#include <stdint.h>

const int RT_SERVOS = 18;
const uint8_t RT_SERVO_IDS[RT_SERVOS] = {1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 13, 14, 15, 16, 17, 18, 21, 22};
const size_t RT_TARGETS_SIZE = 54;
const size_t RT_STATE_SIZE = 96;
const int16_t RT_NO_REPLY = 0x7FFF;
const uint8_t TF_TORQUE_R = 1, TF_TORQUE_L = 2, TF_NECK = 4, TF_DRIVE = 8;
// Keep: change nothing for that group (no torque change, hold its captured pose). The host sends it before it has
// seen a STATE, after a link gap, and for a group torqued from the console that it never asked for.
const uint8_t TF_KEEP_R = 16, TF_KEEP_L = 32, TF_KEEP_N = 64;
const uint8_t SF_ACTIVE = 1, SF_HOLDING = 2, SF_BUS_ERROR = 4, SF_STOP_FRONT = 8, SF_STOP_BACK = 16,
              SF_TORQUE_R = 32, SF_TORQUE_L = 64, SF_NECK_TORQUE = 128;
// STATE flags2 (drive): a wheel tripped (duty at the cap, the wheel not following; latched until RT RESUME), and
// MOTOR STOP from the console during realtime (latched the same way).
const uint8_t DF_FAULT = 1, DF_STOPPED = 2;

struct Targets {
  uint16_t seq;
  uint8_t flags;
  int16_t goals[RT_SERVOS];   // display steps
  uint16_t arm_speed, grip_speed, neck_speed;   // steps/s
  uint16_t arm_torque, grip_torque;             // 0..1000
  int16_t drive_v, drive_w;                     // mm/s, mrad/s
};

struct State {
  uint16_t seq, echo;
  uint8_t flags;
  int16_t present[RT_SERVOS];  // display steps, RT_NO_REPLY when a servo did not answer
  int32_t enc[2];
  uint16_t sonar_cm[4];        // FL, FR, BL, BR; 0xFFFF = nothing
  int8_t load[RT_SERVOS];      // %
  uint8_t temp[RT_SERVOS];     // degrees C
  uint8_t volt_dv;
  uint8_t flags2;              // DF_*
};

inline uint16_t rt_u16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
inline void rt_put16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFF); p[1] = (uint8_t)(v >> 8); }
inline void rt_put32(uint8_t *p, uint32_t v) { for (int i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i)); }

inline bool parse_targets(const uint8_t *b, size_t n, Targets *t) {
  if (n != RT_TARGETS_SIZE || b[0] != 0x01) return false;
  size_t k = 1;
  t->seq = rt_u16(b + k); k += 2;
  t->flags = b[k++];
  for (int i = 0; i < RT_SERVOS; i++, k += 2) t->goals[i] = (int16_t)rt_u16(b + k);
  t->arm_speed = rt_u16(b + k); k += 2;
  t->grip_speed = rt_u16(b + k); k += 2;
  t->neck_speed = rt_u16(b + k); k += 2;
  t->arm_torque = rt_u16(b + k); k += 2;
  t->grip_torque = rt_u16(b + k); k += 2;
  t->drive_v = (int16_t)rt_u16(b + k); k += 2;
  t->drive_w = (int16_t)rt_u16(b + k);
  return true;
}

inline size_t pack_state(const State &s, uint8_t *out) {
  size_t k = 0;
  out[k++] = 0x81;
  rt_put16(out + k, s.seq); k += 2;
  rt_put16(out + k, s.echo); k += 2;
  out[k++] = s.flags;
  for (int i = 0; i < RT_SERVOS; i++, k += 2) rt_put16(out + k, (uint16_t)s.present[i]);
  for (int i = 0; i < 2; i++, k += 4) rt_put32(out + k, (uint32_t)s.enc[i]);
  for (int i = 0; i < 4; i++, k += 2) rt_put16(out + k, s.sonar_cm[i]);
  for (int i = 0; i < RT_SERVOS; i++) out[k++] = (uint8_t)s.load[i];
  for (int i = 0; i < RT_SERVOS; i++) out[k++] = s.temp[i];
  out[k++] = s.volt_dv;
  out[k++] = s.flags2;
  return k;
}
