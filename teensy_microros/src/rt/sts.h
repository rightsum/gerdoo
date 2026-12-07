// Feetech STS3215 packets for the realtime loop: one SYNC_WRITE of goals, one SYNC_READ of the status block.
// Packet: FF FF id len instr params... checksum, len = params + 2, checksum = ~(id + len + instr + params).
#pragma once
#include <stddef.h>
#include <stdint.h>

const uint8_t STS_BROADCAST = 0xFE;
const uint8_t STS_SYNC_READ = 0x82;
const uint8_t STS_SYNC_WRITE = 0x83;
const uint8_t STS_ADDR_ACC = 41;       // acc, goal (2), time (2), speed (2)
const uint8_t STS_ADDR_PRESENT = 56;   // position (2), speed (2), load (2), volt, temp
const uint8_t STS_PRESENT_LEN = 8;

// Sign-magnitude, bit 15 = negative (multi-turn positions and goals).
inline uint16_t enc15(int32_t v) {
  return v < 0 ? (uint16_t)(0x8000 | ((-v) & 0x7FFF)) : (uint16_t)(v & 0x7FFF);
}
inline int32_t dec15(uint16_t v) { return (v & 0x8000) ? -(int32_t)(v & 0x7FFF) : (int32_t)(v & 0x7FFF); }

// The homing offset (register 31) that makes `reading` (0..4095, now) read 2048: reading = actual - offset, and the
// register holds -2047..2047, so the sum is taken a whole turn up or down when it falls outside. -2048 itself has no
// encoding: -2047 then, and the reading lands one count off (2047).
inline int sts_center_offset(int old_ofs, int reading) {
  int ofs = ((old_ofs + (reading - 2048) + 2048) % 4096 + 4096) % 4096 - 2048;   // -2048..2047
  return ofs == -2048 ? -2047 : ofs;
}

inline uint8_t sts_checksum(const uint8_t *pkt, size_t n_without_checksum) {
  uint8_t sum = 0;
  for (size_t i = 2; i < n_without_checksum; i++) sum += pkt[i];
  return (uint8_t)~sum;
}

inline size_t sync_write_goals(const uint8_t *ids, const int32_t *goals_abs, const uint16_t *speeds, uint8_t n,
                               uint8_t acc, uint8_t *out) {
  const uint8_t per = 7;
  size_t k = 0;
  out[k++] = 0xFF; out[k++] = 0xFF; out[k++] = STS_BROADCAST;
  out[k++] = (uint8_t)((per + 1) * n + 4);
  out[k++] = STS_SYNC_WRITE;
  out[k++] = STS_ADDR_ACC;
  out[k++] = per;
  for (uint8_t i = 0; i < n; i++) {
    uint16_t g = enc15(goals_abs[i]);
    out[k++] = ids[i];
    out[k++] = acc;
    out[k++] = (uint8_t)(g & 0xFF); out[k++] = (uint8_t)(g >> 8);
    out[k++] = 0; out[k++] = 0;
    out[k++] = (uint8_t)(speeds[i] & 0xFF); out[k++] = (uint8_t)(speeds[i] >> 8);
  }
  out[k] = sts_checksum(out, k);
  return k + 1;
}

inline size_t sync_read_request(const uint8_t *ids, uint8_t n, uint8_t addr, uint8_t len, uint8_t *out) {
  size_t k = 0;
  out[k++] = 0xFF; out[k++] = 0xFF; out[k++] = STS_BROADCAST;
  out[k++] = (uint8_t)(n + 4);
  out[k++] = STS_SYNC_READ;
  out[k++] = addr;
  out[k++] = len;
  for (uint8_t i = 0; i < n; i++) out[k++] = ids[i];
  out[k] = sts_checksum(out, k);
  return k + 1;
}

struct ServoStatus {
  bool ok;
  int32_t pos_abs;    // multi-turn position (sign-magnitude decoded)
  int16_t load_pct;   // -100..100, sign = direction
  uint8_t volt_dv;    // 0.1 V
  uint8_t temp_c;
};

// Finds servo `id`'s status reply to a SYNC_READ of STS_PRESENT_LEN bytes from STS_ADDR_PRESENT inside buf.
inline bool parse_present_block(const uint8_t *buf, size_t n, uint8_t id, ServoStatus *st) {
  st->ok = false;
  const size_t L = 6 + STS_PRESENT_LEN;  // FF FF id len err data(8) chk
  for (size_t i = 0; i + L <= n; i++) {
    if (buf[i] != 0xFF || buf[i + 1] != 0xFF || buf[i + 2] != id || buf[i + 3] != STS_PRESENT_LEN + 2) continue;
    if (sts_checksum(buf + i, L - 1) != buf[i + L - 1]) continue;
    const uint8_t *d = buf + i + 5;
    st->pos_abs = dec15((uint16_t)(d[0] | (d[1] << 8)));
    uint16_t load = (uint16_t)(d[4] | (d[5] << 8));
    int16_t mag = (int16_t)((load & 0x3FF) / 10);
    st->load_pct = (load & 0x400) ? (int16_t)-mag : mag;
    st->volt_dv = d[6];
    st->temp_c = d[7];
    st->ok = true;
    return true;
  }
  return false;
}
