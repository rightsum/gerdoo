#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>

#include "check.h"
#include "rt/cobs.h"
#include "rt/crc16.h"
#include "rt/safety.h"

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

int main() { return run_all_tests(); }
