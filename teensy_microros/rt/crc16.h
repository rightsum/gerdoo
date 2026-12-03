// CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, not reflected). Check value of "123456789" is 0x29B1.
#pragma once
#include <stddef.h>
#include <stdint.h>

inline uint16_t crc16_ccitt(const uint8_t *p, size_t n) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < n; i++) {
    crc ^= (uint16_t)p[i] << 8;
    for (int b = 0; b < 8; b++) crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
  }
  return crc;
}
