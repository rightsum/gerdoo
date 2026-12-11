#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>

#include "check.h"
#include "src/rt/cobs.h"
#include "src/rt/crc16.h"
#include "src/rt/safety.h"
#include "src/rt/sts.h"
#include "src/rt/frames.h"
#include "src/rt/drive.h"
#include "src/rt/rt_logic.h"
#include "src/dht22.h"

static std::vector<uint8_t> file_bytes(const char *path) {
  std::ifstream f(path, std::ios::binary);
  return std::vector<uint8_t>(std::istreambuf_iterator<char>(f), {});
}

TEST(smoke) { CHECK_EQ(1 + 1, 2); }

TEST(crc16_check_value) {
  const char *s = "123456789";
  CHECK_EQ(crc16_ccitt((const uint8_t *)s, 9), 0x29B1);
}

TEST(cobs_vectors) {
  struct V { std::vector<uint8_t> raw, enc; };
  std::vector<V> vs = {
    {{0x00}, {0x01, 0x01}},
    {{0x00, 0x00}, {0x01, 0x01, 0x01}},
    {{0x00, 0x11, 0x00}, {0x01, 0x02, 0x11, 0x01}},
    {{0x11, 0x22, 0x00, 0x33}, {0x03, 0x11, 0x22, 0x02, 0x33}},
    {{0x11, 0x22, 0x33, 0x44}, {0x05, 0x11, 0x22, 0x33, 0x44}},
    {{0x11, 0x00, 0x00, 0x00}, {0x02, 0x11, 0x01, 0x01, 0x01}},
  };
  V long254, long255;
  long254.enc.push_back(0xFF);
  for (int i = 1; i < 255; i++) { long254.raw.push_back(i); long254.enc.push_back(i); }
  for (int i = 1; i < 256; i++) long255.raw.push_back(i);
  long255.enc = long254.enc; long255.enc.push_back(0x02); long255.enc.push_back(0xFF);
  vs.push_back(long254);
  vs.push_back(long255);
  for (auto &v : vs) {
    uint8_t enc[600], dec[600];
    size_t n = cobs_encode(v.raw.data(), v.raw.size(), enc);
    CHECK_EQ(n, v.enc.size());
    CHECK(memcmp(enc, v.enc.data(), n) == 0);
    size_t m = cobs_decode(v.enc.data(), v.enc.size(), dec);
    CHECK_EQ(m, v.raw.size());
    CHECK(memcmp(dec, v.raw.data(), m) == 0);
  }
}

TEST(frame_roundtrip_and_corruption) {
  uint8_t payload[200], frame[260], back[260];
  for (int i = 0; i < 200; i++) payload[i] = (uint8_t)(i * 37);
  size_t n = frame_wrap(payload, 200, frame);
  CHECK_EQ(frame[n - 1], 0);
  CHECK_EQ(frame_unwrap(frame, n - 1, back), 200u);
  CHECK(memcmp(back, payload, 200) == 0);
  frame[10] ^= 0x40;
  CHECK_EQ(frame_unwrap(frame, n - 1, back), 0u);
}

TEST(python_frame_fixture) {
  auto frame = file_bytes("../teleop/fixtures/teensy_wrap.bin");
  auto want = file_bytes("../teleop/fixtures/teensy_wrap.payload.bin");
  CHECK(!frame.empty() && !want.empty());
  uint8_t back[400];
  size_t n = frame_unwrap(frame.data(), frame.size() - 1, back);
  CHECK_EQ(n, want.size());
  CHECK(memcmp(back, want.data(), n) == 0);
}

TEST(clamp_inside_and_outside) {
  JointLimit lim{true, 1000, 3000};
  CHECK_EQ(clamp_goal(2500, lim, 2480, 60), 2500);
  CHECK_EQ(clamp_goal(3500, lim, 2990, 60), 3000);   // range first
  CHECK_EQ(clamp_goal(500, lim, 2000, 60), 1940);    // then at most 60 steps from present
  CHECK_EQ(clamp_goal(2100, lim, 2000, 60), 2060);
}

TEST(unknown_limit_holds) {
  JointLimit lim{false, 0, 4095};
  CHECK_EQ(clamp_goal(3000, lim, 1234, 60), 1234);
}

TEST(known_limits_are_linear_not_wrapped) {
  // A +/-90 deg pan range around 2048 spans 2048 steps: the short way round would leave the range (review I4).
  JointLimit pan{true, 1024, 3072};
  CHECK_EQ(clamp_goal(3072, pan, 1024, 60), 1084);   // up through the range, not round the back
  CHECK_EQ(clamp_goal(1024, pan, 3072, 60), 3012);
  JointLimit any{true, 0, 4095};
  CHECK_EQ(clamp_goal(5, any, 4090, 60), 4030);      // a full-turn range is a wall at the seam
}

TEST(seam_conversion) {
  int32_t out = 0;
  CHECK(display_to_multiturn(4090, 5, &out));
  CHECK_EQ(out, 4101);
  CHECK(display_to_multiturn(-10, 100, &out));
  CHECK_EQ(out, 100);
  CHECK(display_to_multiturn(10000, 1904, &out));   // 10000 is display 1808: +96
  CHECK_EQ(out, 10096);
}

TEST(watchdog_holds_after_200ms) {
  Watchdog w;
  CHECK(w.holding(0));          // nothing received yet: hold
  w.frame(0);
  CHECK(!w.holding(199));
  CHECK(w.holding(201));
  w.frame(300);
  CHECK(!w.holding(300));
}

TEST(signed15_codec) {
  CHECK_EQ(enc15(2048), 0x0800);
  CHECK_EQ(enc15(-100), 0x8064);
  CHECK_EQ(dec15(enc15(-30719)), -30719);
  CHECK_EQ(dec15(0x7FFF), 32767);
}

TEST(sync_write_two_servos) {
  const uint8_t ids[2] = {1, 2};
  const int32_t goals[2] = {2048, -100};
  const uint16_t speeds[2] = {1000, 500};
  uint8_t out[64];
  size_t n = sync_write_goals(ids, goals, speeds, 2, 50, out);
  const uint8_t want[] = {0xFF, 0xFF, 0xFE, 0x14, 0x83, 0x29, 0x07,
                          0x01, 0x32, 0x00, 0x08, 0x00, 0x00, 0xE8, 0x03,
                          0x02, 0x32, 0x64, 0x80, 0x00, 0x00, 0xF4, 0x01, 0x07};
  CHECK_EQ(n, sizeof(want));
  CHECK(memcmp(out, want, sizeof(want)) == 0);
}

TEST(sync_read_request_packet) {
  const uint8_t ids[2] = {1, 2};
  uint8_t out[16];
  size_t n = sync_read_request(ids, 2, 56, 8, out);
  const uint8_t want[] = {0xFF, 0xFF, 0xFE, 0x06, 0x82, 0x38, 0x08, 0x01, 0x02, 0x36};
  CHECK_EQ(n, sizeof(want));
  CHECK(memcmp(out, want, sizeof(want)) == 0);
}

TEST(parse_status_block) {
  const uint8_t reply[] = {0xFF, 0xFF, 0x01, 0x0A, 0x00, 0x34, 0x08, 0x00, 0x00, 0x2C, 0x05, 0x78, 0x28, 0xE7};
  ServoStatus st{};
  CHECK(parse_present_block(reply, sizeof(reply), 1, &st));
  CHECK(st.ok);
  CHECK_EQ(st.pos_abs, 2100);
  CHECK_EQ(st.load_pct, -30);
  CHECK_EQ(st.volt_dv, 120);
  CHECK_EQ(st.temp_c, 40);
  ServoStatus missing{};
  CHECK(!parse_present_block(reply, sizeof(reply), 2, &missing));   // servo 2 did not answer
  CHECK(!missing.ok);
  uint8_t bad[sizeof(reply)];
  memcpy(bad, reply, sizeof(reply));
  bad[13] ^= 1;
  ServoStatus st2{};
  CHECK(!parse_present_block(bad, sizeof(bad), 1, &st2));
}

TEST(python_targets_fixture) {
  auto b = file_bytes("../teleop/fixtures/teensy_targets.bin");
  CHECK_EQ(b.size(), RT_TARGETS_SIZE);
  Targets t{};
  CHECK(parse_targets(b.data(), b.size(), &t));
  CHECK_EQ(t.seq, 513);
  CHECK_EQ(t.flags, TF_TORQUE_R | TF_NECK);
  for (int i = 0; i < RT_SERVOS; i++) CHECK_EQ(t.goals[i], 2048 + 10 * i - 90);
  CHECK_EQ(t.arm_speed, 1500); CHECK_EQ(t.grip_speed, 800); CHECK_EQ(t.neck_speed, 2000);
  CHECK_EQ(t.arm_torque, 600); CHECK_EQ(t.grip_torque, 400);
  CHECK_EQ(t.drive_v, -150); CHECK_EQ(t.drive_w, 300);
  b[0] = 0x81;
  CHECK(!parse_targets(b.data(), b.size(), &t));
  CHECK(!parse_targets(b.data(), 20, &t));
}

TEST(state_pack_for_python) {
  State s{};
  s.seq = 7; s.echo = 513; s.flags = SF_ACTIVE | SF_TORQUE_R | SF_NECK_TORQUE;
  for (int i = 0; i < RT_SERVOS; i++) { s.present[i] = (int16_t)(2000 + i); s.load[i] = (int8_t)(i - 9); s.temp[i] = (uint8_t)(30 + i); }
  s.present[3] = RT_NO_REPLY;
  s.enc[0] = 123456; s.enc[1] = -654321;
  s.sonar_cm[0] = 18; s.sonar_cm[1] = 120; s.sonar_cm[2] = 0xFFFF; s.sonar_cm[3] = 85;
  s.volt_dv = 121;
  s.flags2 = DF_STOPPED;
  uint8_t out[RT_STATE_SIZE];
  CHECK_EQ(pack_state(s, out), RT_STATE_SIZE);
  CHECK_EQ(out[0], 0x81);
  FILE *f = fopen("build/teensy_state_cpp.bin", "wb");
  if (f) { fwrite(out, 1, RT_STATE_SIZE, f); fclose(f); }
}

TEST(diff_drive_kinematics) {
  float vl, vr;
  diff_drive(200, 0, 291.3f, &vl, &vr);
  CHECK(vl == 200.0f && vr == 200.0f);
  diff_drive(0, 1000, 291.3f, &vl, &vr);          // 1 rad/s counter-clockwise: left back, right forward
  CHECK(vl < -145.0f && vl > -146.0f && vr > 145.0f && vr < 146.0f);
}

TEST(wheel_speed_from_counts) {
  // 1000 counts per turn, r = 33.15 mm: 100 counts in 0.1 s = 0.1 turn/0.1 s = 1 turn/s = 208.3 mm/s
  float v = wheel_mm_s(100, 1000.0f, 33.15f, 0.1f);
  CHECK(v > 208.0f && v < 208.6f);
}

TEST(pi_converges_and_resets) {
  SpeedPI pi{0.002f, 0.02f, 0.0f, 0.4f};
  float speed = 0.0f;                              // first-order plant: 600 mm/s at full duty, tau 0.1 s
  for (int k = 0; k < 300; k++) {
    float duty = pi.step(200.0f, speed, 0.01f);
    CHECK(duty <= 0.4f && duty >= -0.4f);
    speed += (600.0f * duty - speed) * 0.1f;
  }
  CHECK(speed > 190.0f && speed < 210.0f);
  CHECK(pi.step(0.0f, speed, 0.01f) == 0.0f);
  CHECK(pi.i == 0.0f);
}

TEST(stop_rule_front_and_back) {
  uint16_t s[4] = {14, 80, 0xFFFF, 0xFFFF};
  uint32_t age[4] = {20, 20, 20, 20};
  uint8_t f = 0;
  CHECK_EQ(stop_rule(200, s, age, &f), 0);          // forward blocked at 14 cm
  CHECK(f & SF_STOP_FRONT);
  f = 0;
  CHECK_EQ(stop_rule(-200, s, age, &f), -200);      // reverse is free
  CHECK(!(f & SF_STOP_BACK));
  uint16_t back[4] = {0xFFFF, 0xFFFF, 90, 12};
  f = 0;
  CHECK_EQ(stop_rule(-150, back, age, &f), 0);
  CHECK(f & SF_STOP_BACK);
}

TEST(stop_rule_stale_reading_caps_not_trusts) {
  uint16_t s[4] = {80, 80, 0xFFFF, 0xFFFF};
  uint32_t age[4] = {400, 400, 20, 20};             // front readings older than 150 ms
  uint8_t f = 0;
  CHECK_EQ(stop_rule(250, s, age, &f), 50);         // creep, don't trust
}

TEST(stop_rule_stale_close_reading_still_blocks) {  // phase 4 review I1: no creeping through the 15 cm stop
  uint16_t s[4] = {12, 0xFFFF, 0xFFFF, 0xFFFF};
  uint32_t age[4] = {400, 400, 20, 20};
  uint8_t f = 0;
  CHECK_EQ(stop_rule(250, s, age, &f), 0);          // only a fresh reading over 15 cm clears it
  CHECK(f & SF_STOP_FRONT);
}

TEST(sonar_track_keeps_a_close_reading_when_silent) {
  uint16_t cm = 0xFFFF;
  uint32_t age = 0;
  sonar_track(true, false, 12, 1000, 1020, &cm, &age);   // OK reading at 12 cm
  CHECK_EQ(cm, 12);
  CHECK_EQ(age, 20u);
  sonar_track(false, false, 0, 1000, 1500, &cm, &age);   // the sensor goes silent
  CHECK_EQ(cm, 12);                                      // the close reading stays, stale
  CHECK(age > SONAR_FRESH_MS);
  sonar_track(false, true, 0, 1600, 1610, &cm, &age);    // a fresh FAR (nothing in range) clears it
  CHECK_EQ(cm, 0xFFFF);
  CHECK_EQ(age, 10u);
}

TEST(sonar_schedule) {
  CHECK_EQ(sonar_mask(100, 0), 0b0011);
  CHECK_EQ(sonar_mask(-100, 0), 0b1100);
  CHECK_EQ(sonar_mask(0, 300), 0b1111);
  CHECK_EQ(sonar_mask(0, 0), 0b1111);
}

TEST(ramp_limits_change) {
  CHECK_EQ(ramp(0, 300, 5), 5);
  CHECK_EQ(ramp(298, 300, 5), 300);
  CHECK_EQ(ramp(100, -100, 5), 95);
}

TEST(keep_bits_in_targets) {
  CHECK_EQ(TF_KEEP_R, 16);
  CHECK_EQ(TF_KEEP_L, 32);
  CHECK_EQ(TF_KEEP_N, 64);
}

TEST(decide_host_turns_on_and_off_its_own_group) {
  GroupState g{};
  GroupStep st = decide_group(g, /*req*/ true, /*keep*/ false, /*holding*/ false);
  CHECK(st.torque && !st.use_hold && g.host_owned);
  st = decide_group(g, false, false, false);
  CHECK(!st.torque);                                 // the host switched it on, so it may switch it off
}

TEST(decide_never_drops_a_group_the_host_never_owned) {
  GroupState g{};
  g.applied = true;                                  // torqued from the console before realtime started (review I1)
  GroupStep st = decide_group(g, false, false, false);
  CHECK(st.torque && st.use_hold);
}

TEST(decide_keep_and_holding_change_nothing) {
  GroupState g{};
  g.applied = true; g.host_owned = true;
  GroupStep st = decide_group(g, false, true, false);  // keep: masked by the host after a link gap (review C1)
  CHECK(st.torque && st.use_hold);
  GroupState h{};
  st = decide_group(h, true, false, true);           // watchdog hold: no torque change, even to on
  CHECK(!st.torque);
}

TEST(hold_capture_uses_last_good_position) {
  int32_t pos[2] = {2100, 1500};
  bool seen[2] = {true, true};                       // servo 1 missed this tick's reply (review C3) but was read before
  bool valid[2] = {false, false};
  int16_t hold[2] = {0, 0};
  capture_hold(pos, seen, hold, valid, 0, 2);
  CHECK_EQ(hold[0], 2100);
  CHECK_EQ(hold[1], 1500);                           // last good reading, not left at 0
  CHECK(valid[0] && valid[1]);
}

TEST(hold_capture_skips_a_servo_never_read) {        // phase 4 review I6: no made-up hold target
  int32_t pos[2] = {2100, 0};
  bool seen[2] = {true, false};
  bool valid[2] = {false, false};
  int16_t hold[2] = {0, 0};
  capture_hold(pos, seen, hold, valid, 0, 2);
  CHECK(valid[0] && !valid[1]);
  pos[1] = 1800;                                     // its first reply arrives while the group holds
  seen[1] = true;
  fill_hold(pos, seen, hold, valid, 0, 2);
  CHECK(valid[1]);
  CHECK_EQ(hold[1], 1800);
}

TEST(torque_limit_zero_means_unchanged) {            // phase 4 review C1: a keep frame must not weaken held arms
  CHECK_EQ(torque_limit_to_write(0, 600), -1);
  CHECK_EQ(torque_limit_to_write(600, 600), -1);
  CHECK_EQ(torque_limit_to_write(700, 600), 700);
  CHECK_EQ(torque_limit_to_write(50, 600), 100);     // floor 10 %
}

TEST(heartbeat_expires_and_wraps) {
  CHECK(!heartbeat_expired(1000, 990, 30000));
  CHECK(heartbeat_expired(50000, 10000, 30000));
  CHECK(!heartbeat_expired(5, 0xFFFFFFF0u, 30000));   // micros() wrap
}

static DriveConfig test_cfg() { return DriveConfig{33.15f, 291.3f, 0.40f, 300, 1000, 5, 20, {1, 1}}; }

static DriveInputs fwd(uint32_t now_us, int32_t el, int32_t er, int16_t v = 200) {
  DriveInputs in{};
  in.tf_drive = true;
  in.counts_per_rev = 1000;
  in.cmd_v = v;
  in.enc[0] = el;
  in.enc[1] = er;
  in.now_us = now_us;
  for (int j = 0; j < 4; j++) { in.sonar_cm[j] = 0xFFFF; in.sonar_age_ms[j] = 20; }
  return in;
}

// A first-order wheel: counts advance with duty (600 mm/s at full duty, tau 0.1 s); 1000 counts per turn.
struct Plant { float speed[2] = {0, 0}; float counts[2] = {0, 0}; };
static void plant_step(Plant &p, const DriveLoop &L, float dt, bool en) {
  for (int k = 0; k < 2; k++) {
    float duty = en ? L.duty[k] : 0.0f;
    p.speed[k] += (600.0f * duty - p.speed[k]) * (dt / 0.1f);
    p.counts[k] += p.speed[k] * dt / (2.0f * 3.14159265f * 33.15f) * 1000.0f;
  }
}

TEST(drive_step_hold_stops_at_once) {                // Review Focus 3, host
  DriveLoop L;
  Plant p;
  uint8_t f = 0, f2 = 0;
  uint32_t t = 0;
  bool en = false;
  for (int k = 0; k < 100; k++) {
    t += 10000;
    en = drive_step(L, test_cfg(), fwd(t, (int32_t)p.counts[0], (int32_t)p.counts[1]), &f, &f2);
    plant_step(p, L, 0.01f, en);
  }
  CHECK(en && L.duty[0] > 0.0f);
  DriveInputs in = fwd(t + 10000, (int32_t)p.counts[0], (int32_t)p.counts[1]);
  in.holding = true;
  CHECK(!drive_step(L, test_cfg(), in, &f, &f2));
  CHECK(L.duty[0] == 0.0f && L.duty[1] == 0.0f && L.v == 0);
}

TEST(drive_step_ignores_a_stall_and_an_encoder_jump) {   // phase 4 review I3
  DriveLoop L;
  Plant p;
  uint8_t f = 0, f2 = 0;
  uint32_t t = 0;
  for (int k = 0; k < 150; k++) {
    t += 10000;
    bool en = drive_step(L, test_cfg(), fwd(t, (int32_t)p.counts[0], (int32_t)p.counts[1]), &f, &f2);
    plant_step(p, L, 0.01f, en);
  }
  float before = L.duty[0];
  t += 300000;                                        // a 300 ms loop stall: the wheels kept turning
  plant_step(p, L, 0.3f, true);
  drive_step(L, test_cfg(), fwd(t, (int32_t)p.counts[0], (int32_t)p.counts[1]), &f, &f2);
  CHECK(L.duty[0] > before - 0.05f);                  // no -40 % kick from a 0.01 s assumption
  t += 10000;
  drive_step(L, test_cfg(), fwd(t, 0, 0), &f, &f2);   // ENC ZERO / a jump of thousands of counts
  CHECK(L.duty[0] > before - 0.05f && L.duty[0] < 0.39f);
}

TEST(drive_step_trips_a_wheel_that_does_not_follow) {   // phase 4 review I3: dead encoder, stalled or reversed wheel
  DriveLoop L;
  uint8_t f = 0, f2 = 0;
  uint32_t t = 0;
  bool en = true;
  for (int k = 0; k < 400 && en; k++) {
    t += 10000;
    en = drive_step(L, test_cfg(), fwd(t, 0, 0), &f, &f2);   // the encoders never move
  }
  CHECK(!en && L.tripped && (f2 & DF_FAULT));
  CHECK(!drive_step(L, test_cfg(), fwd(t + 10000, 500, 500), &f, &f2));   // latched until restart
  L.restart();
  CHECK(!L.tripped);
}

TEST(drive_step_motor_stop_latches_the_wheels_off) {   // phase 4 review I4
  DriveLoop L;
  uint8_t f = 0, f2 = 0;
  L.stopped = true;
  CHECK(!drive_step(L, test_cfg(), fwd(10000, 0, 0), &f, &f2));
  CHECK(f2 & DF_STOPPED);
  CHECK(L.duty[0] == 0.0f);
}

TEST(drive_step_never_creeps_into_a_stale_close_obstacle) {   // phase 4 review I1, end to end
  DriveLoop L;
  Plant p;
  uint8_t f = 0, f2 = 0;
  uint32_t t = 0;
  for (int k = 0; k < 3000; k++) {                  // 30 s of full forward stick
    t += 10000;
    DriveInputs in = fwd(t, (int32_t)p.counts[0], (int32_t)p.counts[1], 300);
    in.sonar_cm[0] = 12;
    in.sonar_age_ms[0] = (k % 24) * 10;               // read every 240 ms: stale for part of each cycle
    bool en = drive_step(L, test_cfg(), in, &f, &f2);
    plant_step(p, L, 0.01f, en);
  }
  CHECK(p.counts[0] < 5.0f && p.counts[1] < 5.0f);    // it did not move
}

// Gears (log 077): the stop line moves out with speed, 15 cm + 0.3 s of travel, in both directions.
TEST(stop_distance_grows_with_speed) {
  uint32_t age[4] = {20, 20, 20, 20};
  struct { int16_t v; uint16_t stops, passes; } rows[] = {
      {1, 15, 16},      // creeping: the old 15 cm
      {300, 24, 25},    // 15 + 9 cm
      {450, 28, 29},    // 15 + 13.5 cm
  };
  for (auto &r : rows) {
    for (int dir : {1, -1}) {
      int a = dir > 0 ? 0 : 2;
      int16_t v = (int16_t)(dir * r.v);
      uint8_t stop_flag = dir > 0 ? SF_STOP_FRONT : SF_STOP_BACK;
      uint16_t s[4] = {0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF};
      uint8_t f = 0;
      s[a + 1] = r.stops;
      CHECK_EQ(stop_rule(v, s, age, &f), 0);
      CHECK(f & stop_flag);
      s[a + 1] = r.passes;
      f = 0;
      CHECK_EQ(stop_rule(v, s, age, &f), v);
      CHECK(!(f & stop_flag));
    }
  }
}

TEST(stop_distance_stale_close_reading_still_blocks_at_speed) {   // a stale reading inside the line still stops
  uint16_t s[4] = {27, 0xFFFF, 0xFFFF, 0xFFFF};
  uint32_t age[4] = {400, 400, 20, 20};
  uint8_t f = 0;
  CHECK_EQ(stop_rule(450, s, age, &f), 0);
  CHECK(f & SF_STOP_FRONT);
  uint16_t far[4] = {80, 80, 0xFFFF, 0xFFFF};
  f = 0;
  CHECK_EQ(stop_rule(450, far, age, &f), STALE_CAP_MM_S);   // a stale clear reading: still only a creep
}

TEST(drive_caps_are_what_drive_step_clamps_to) {
  CHECK_EQ(DRIVE_V_MAX, 450);
  CHECK_EQ(DRIVE_W_MAX, 1600);
  CHECK(DRIVE_MAX_DUTY == 0.95f);
  DriveConfig c{33.15f, 291.3f, DRIVE_MAX_DUTY, DRIVE_V_MAX, DRIVE_W_MAX, 5, 20, {1, 1}};
  DriveLoop L;
  uint8_t f = 0, f2 = 0;
  uint32_t t = 0;
  for (int k = 0; k < 200; k++) {                    // 2 s at a far-too-fast command: the ramp stops at the cap
    t += 10000;
    DriveInputs in = fwd(t, 0, 0, 2000);
    in.enc[0] = in.enc[1] = (int32_t)(k * 22);       // the wheels roughly follow: no trip
    drive_step(L, c, in, &f, &f2);
  }
  CHECK_EQ(L.v, 450);
  L.restart();
  float top = 0.0f;
  for (int k = 0; k < 400 && !L.tripped; k++) {      // a stalled wheel: the duty climbs to the cap, never past it
    t += 10000;
    drive_step(L, c, fwd(t, 0, 0, 2000), &f, &f2);
    top = fabsf(L.duty[0]) > top ? fabsf(L.duty[0]) : top;
  }
  CHECK(top > 0.94f && top <= 0.95f);
  L.restart();
  for (int k = 0; k < 200; k++) {
    t += 10000;
    DriveInputs in = fwd(t, -k * 11, k * 11, 0);     // turning in place, the wheels following
    in.cmd_w = 5000;
    drive_step(L, c, in, &f, &f2);
  }
  CHECK_EQ(L.w, 1600);
}

TEST(state_carries_drive_flags) {
  State s{};
  s.flags2 = DF_FAULT | DF_STOPPED;
  uint8_t out[RT_STATE_SIZE];
  CHECK_EQ(pack_state(s, out), RT_STATE_SIZE);
  CHECK_EQ(RT_STATE_SIZE, 96u);
  CHECK_EQ(out[95], DF_FAULT | DF_STOPPED);
}

TEST(hold_goal_is_step_limited) {
  JointLimit lim{true, 1000, 3000};
  CHECK_EQ(hold_goal(2500, lim, 2000, 60), 2060);    // even a hold goal moves at most 60 steps a tick
  JointLimit unknown{false, 0, 4095};
  CHECK_EQ(hold_goal(2500, unknown, 2000, 60), 2060);
}

// NECK CENTER: the offset that makes the current reading 2048 (reading = actual - offset, offset in +-2047).
TEST(center_offset_moves_the_reading_to_2048) {
  CHECK_EQ(sts_center_offset(85, 4047), -2012);    // the real pan servo, 2026-12-07: ahead read 4047
  CHECK_EQ(sts_center_offset(0, 2048), 0);
  CHECK_EQ(sts_center_offset(0, 3000), 952);
  CHECK_EQ(sts_center_offset(2000, 3000), -1144);  // 2952 is past +2047: the same offset one turn down
  CHECK_EQ(sts_center_offset(-2000, 100), 148);    // -3948 is past -2047: one turn up
  for (int old_ofs : {-2047, -500, 0, 85, 2047})
    for (int reading = 0; reading < 4096; reading += 7) {
      int ofs = sts_center_offset(old_ofs, reading);
      CHECK(ofs >= -2047 && ofs <= 2047);
      int after = (((reading - (ofs - old_ofs)) % 4096) + 4096) % 4096;
      CHECK(after == 2048 || after == 2047 || after == 2049);   // +-2048 itself can't be stored: one count off
    }
}

// ---- DHT22 (temperature and humidity, pin 19): decoding the edges the ISR timestamps ----

// The edges one real exchange produces, as the ISR records them (time in µs, the line level right after the edge):
// our release (line rises), the sensor's 80 µs low + 80 µs high answer, then per bit 50 µs low and 26 µs (0) or
// 70 µs (1) high, and the sensor letting go at the end. jitter_us is added to every high pulse.
static void dht_frame(const uint8_t bytes[5], std::vector<uint32_t> &us, std::vector<uint8_t> &lv,
                      int jitter_us = 0, int skip_release = 0) {
  uint32_t t = 1000;
  us.clear(); lv.clear();
  auto edge = [&](uint8_t level, uint32_t dt) { t += dt; us.push_back(t); lv.push_back(level); };
  if (!skip_release) edge(1, 0);   // we let go: the pull-up lifts the line
  edge(0, 30);                     // the sensor answers: low 80
  edge(1, 80);                     // high 80
  edge(0, 80);
  for (int i = 0; i < 40; i++) {
    bool one = bytes[i / 8] & (0x80 >> (i % 8));
    edge(1, 50);                                   // 50 µs low before every bit
    edge(0, (one ? 70 : 26) + jitter_us);          // the bit is the high width
  }
  edge(1, 50);                     // the sensor lets go
}

TEST(dht22_decodes_a_reading) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEE};   // 65.2 %, 35.1 °C
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OK);
  CHECK(t > 35.09f && t < 35.11f);
  CHECK(rh > 65.19f && rh < 65.21f);
}

TEST(dht22_decodes_below_zero) {
  const uint8_t b[5] = {0x01, 0x90, 0x80, 0x65, 0x76};   // 40.0 %, -10.1 °C (sign bit, not two's complement)
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OK);
  CHECK(t < -10.09f && t > -10.11f);
  CHECK(rh > 39.99f && rh < 40.01f);
}

TEST(dht22_does_not_need_the_release_edge) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEE};
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv, 0, 1);
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OK);
  CHECK(t > 35.09f && t < 35.11f);
}

TEST(dht22_tolerates_late_interrupts) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEE};
  float t = 0, rh = 0;
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv, 12);            // every high pulse 12 µs long: 38 still a 0
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OK);
  dht_frame(b, us, lv, -12);           // and 12 µs short: 58 still a 1
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OK);
  CHECK(rh > 65.19f && rh < 65.21f);
}

TEST(dht22_rejects_a_bad_checksum) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEF};
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  float t = 1, rh = 1;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_BAD_CHECKSUM);
  CHECK(t == 1 && rh == 1);            // outputs untouched on failure
}

TEST(dht22_no_edges_is_no_reply) {
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(nullptr, nullptr, 0, &t, &rh), DHT22_NO_REPLY);
  const uint32_t us[1] = {5};
  const uint8_t lv[1] = {1};           // only our own release: nobody answered
  CHECK_EQ(dht22Decode(us, lv, 1, &t, &rh), DHT22_NO_REPLY);
}

TEST(dht22_a_cut_off_reply_is_short) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEE};
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), 40, &t, &rh), DHT22_SHORT);
}

TEST(dht22_rejects_a_stretched_pulse) {
  const uint8_t b[5] = {0x02, 0x8C, 0x01, 0x5F, 0xEE};
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  for (size_t i = 61; i < us.size(); i++) us[i] += 200;   // edge 61 is a fall: one high pulse held 200 µs too long
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_BAD_PULSE);
}

TEST(dht22_rejects_impossible_humidity) {
  const uint8_t b[5] = {0x03, 0xE9, 0x00, 0xC8, 0xB4};    // 100.1 %, 20.0 °C, checksum right
  std::vector<uint32_t> us; std::vector<uint8_t> lv;
  dht_frame(b, us, lv);
  float t = 0, rh = 0;
  CHECK_EQ(dht22Decode(us.data(), lv.data(), us.size(), &t, &rh), DHT22_OUT_OF_RANGE);
}

TEST(dht22_result_names) {
  CHECK(std::strcmp(dht22ResultName(DHT22_OK), "ok") == 0);
  CHECK(std::strcmp(dht22ResultName(DHT22_NO_REPLY), "no_reply") == 0);
  CHECK(std::strcmp(dht22ResultName(DHT22_BAD_CHECKSUM), "bad_checksum") == 0);
  CHECK(std::strcmp(dht22ResultName(DHT22_NOT_READ), "not_read") == 0);
  CHECK(std::strcmp(dht22ResultName(DHT22_NO_TIMER), "no_timer") == 0);
}

int main() { return run_all_tests(); }
