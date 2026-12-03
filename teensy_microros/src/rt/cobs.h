// COBS framing for the realtime USB link (SerialUSB2). A wire frame is cobs(payload + crc16_le) + 0x00.
// Mirrors teleop/teleopd/teleopd/teensy_proto.py byte for byte.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "crc16.h"

const size_t RT_MAX_PAYLOAD = 256;

// Encodes n bytes; returns the encoded length (no delimiter). out needs n + n/254 + 2 bytes.
inline size_t cobs_encode(const uint8_t *in, size_t n, uint8_t *out) {
  uint8_t *enc = out, *codep = enc++;
  uint8_t code = 1;
  for (size_t i = 0; i < n; i++) {
    uint8_t byte = in[i];
    if (byte) { *enc++ = byte; code++; }
    if (!byte || code == 0xFF) {
      *codep = code;
      code = 1;
      codep = enc;
      if (!byte || i + 1 < n) enc++;
    }
  }
  *codep = code;
  return (size_t)(enc - out);
}

// Decodes a frame without its 0x00 delimiter. Returns the decoded length, or 0 if the frame is malformed.
inline size_t cobs_decode(const uint8_t *in, size_t n, uint8_t *out) {
  size_t i = 0, o = 0;
  while (i < n) {
    uint8_t code = in[i++];
    if (code == 0 || i + code - 1 > n) return 0;
    for (uint8_t k = 1; k < code; k++) {
      if (in[i] == 0) return 0;
      out[o++] = in[i++];
    }
    if (code != 0xFF && i < n) out[o++] = 0;
  }
  return o;
}

// payload -> cobs(payload + crc16 little-endian) + 0x00. Returns the frame length including the delimiter.
inline size_t frame_wrap(const uint8_t *payload, size_t n, uint8_t *out) {
  uint8_t tmp[RT_MAX_PAYLOAD + 2];
  if (n > RT_MAX_PAYLOAD) return 0;
  memcpy(tmp, payload, n);
  uint16_t crc = crc16_ccitt(payload, n);
  tmp[n] = (uint8_t)(crc & 0xFF);
  tmp[n + 1] = (uint8_t)(crc >> 8);
  size_t m = cobs_encode(tmp, n + 2, out);
  out[m] = 0;
  return m + 1;
}

// frame bytes (without the delimiter) -> payload. Returns the payload length, or 0 on a COBS or CRC error.
inline size_t frame_unwrap(const uint8_t *frame, size_t n, uint8_t *out) {
  uint8_t tmp[RT_MAX_PAYLOAD + 4];
  if (n > RT_MAX_PAYLOAD + 4) return 0;
  size_t m = cobs_decode(frame, n, tmp);
  if (m < 3) return 0;
  uint16_t want = (uint16_t)(tmp[m - 2] | (tmp[m - 1] << 8));
  if (crc16_ccitt(tmp, m - 2) != want) return 0;
  memcpy(out, tmp, m - 2);
  return m - 2;
}
