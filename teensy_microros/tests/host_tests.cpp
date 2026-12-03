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

TEST(step_limit_across_the_seam) {
  JointLimit lim{false, 0, 0};
  JointLimit any{true, 0, 4095};
  CHECK_EQ(clamp_goal(5, any, 4090, 60), 5);        // 11 steps forward over the seam, not 4085 back
  CHECK_EQ(clamp_goal(100, any, 4086, 60), 50);     // 110 forward, limited to 60: 4086 + 60 = 4146 -> 50
  (void)lim;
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

int main() { return run_all_tests(); }
