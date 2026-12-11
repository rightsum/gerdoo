// DHT22 / AM2302 temperature and humidity: decoding one reply from the edges an interrupt timestamped.
//
// Pure, so it runs in the host tests (make host-test). The Teensy side (climate.ino) pulls the line low for about a
// millisecond, lets go, and records every edge's time and the level right after it; nothing blocks. A reply is the
// sensor's 80 µs low + 80 µs high, then 40 bits, each a 50 µs low followed by a high whose width is the bit:
// about 26 µs for 0, 70 µs for 1. Bytes: humidity ×10 (2), temperature ×10 with the top bit as the sign (2),
// checksum = low byte of the sum of the other four.
#pragma once
#include <stdint.h>

enum Dht22Result : uint8_t {
  DHT22_OK,
  DHT22_NOT_READ,       // no attempt finished yet
  DHT22_NO_REPLY,       // no high pulse at all: unplugged, unpowered, or the wrong pin
  DHT22_SHORT,          // fewer than 40 bits arrived
  DHT22_BAD_PULSE,      // a bit's high pulse outside 10..110 µs
  DHT22_BAD_CHECKSUM,
  DHT22_OUT_OF_RANGE,   // checksum fine but outside what the sensor can measure
  DHT22_NO_TIMER,       // the Teensy had no free timer for the start pulse (firmware side, climate.ino)
};

inline const char *dht22ResultName(Dht22Result r) {
  switch (r) {
    case DHT22_OK:           return "ok";
    case DHT22_NOT_READ:     return "not_read";
    case DHT22_NO_REPLY:     return "no_reply";
    case DHT22_SHORT:        return "short";
    case DHT22_BAD_PULSE:    return "bad_pulse";
    case DHT22_BAD_CHECKSUM: return "bad_checksum";
    case DHT22_OUT_OF_RANGE: return "out_of_range";
    case DHT22_NO_TIMER:     return "no_timer";
  }
  return "?";
}

const uint32_t DHT22_ONE_ABOVE_US = 48;   // halfway between 26 and 70: tolerates ±20 µs of interrupt latency
const uint32_t DHT22_PULSE_MIN_US = 10;
const uint32_t DHT22_PULSE_MAX_US = 110;

// us[i]: time of edge i (µs, wrapping is fine); level[i]: the line's level right after it. On DHT22_OK writes
// *tempC and *rh; on anything else leaves them alone.
inline Dht22Result dht22Decode(const uint32_t *us, const uint8_t *level, uint32_t n, float *tempC, float *rh) {
  // Every complete high pulse (a rise followed by a fall). The data are the last 40: before them come our own
  // release (if the interrupt saw it) and the sensor's 80 µs answer.
  uint32_t width[48];
  uint32_t count = 0;
  bool high = false;
  uint32_t riseAt = 0;
  for (uint32_t i = 0; i < n; i++) {
    if (level[i]) { high = true; riseAt = us[i]; continue; }
    if (!high) continue;
    high = false;
    if (count == 48) {                        // keep the newest 48
      for (uint32_t k = 1; k < 48; k++) width[k - 1] = width[k];
      count = 47;
    }
    width[count++] = us[i] - riseAt;
  }
  if (count == 0) return DHT22_NO_REPLY;
  if (count < 40) return DHT22_SHORT;

  uint8_t b[5] = {0, 0, 0, 0, 0};
  const uint32_t *bits = width + (count - 40);
  for (uint32_t i = 0; i < 40; i++) {
    if (bits[i] < DHT22_PULSE_MIN_US || bits[i] > DHT22_PULSE_MAX_US) return DHT22_BAD_PULSE;
    if (bits[i] > DHT22_ONE_ABOVE_US) b[i / 8] |= 0x80 >> (i % 8);
  }
  if ((uint8_t)(b[0] + b[1] + b[2] + b[3]) != b[4]) return DHT22_BAD_CHECKSUM;

  float h = ((b[0] << 8) | b[1]) / 10.0f;
  float t = (((b[2] & 0x7F) << 8) | b[3]) / 10.0f;
  if (b[2] & 0x80) t = -t;
  if (h > 100.0f || t < -40.0f || t > 80.0f) return DHT22_OUT_OF_RANGE;
  *tempC = t;
  *rh = h;
  return DHT22_OK;
}
