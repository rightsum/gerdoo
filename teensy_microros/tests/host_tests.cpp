#include <cstring>
#include <fstream>
#include <iterator>
#include <vector>

#include "check.h"
#include "rt/cobs.h"
#include "rt/crc16.h"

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

int main() { return run_all_tests(); }
