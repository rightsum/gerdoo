// ---------------------------------------------------------------------------
// Realtime link for VR teleoperation (docs/superpowers/plans/2026-12-03-vr-teleop-phase2-*.md).
// teleopd sends TARGETS frames on SerialUSB2 (COBS + CRC-16, src/rt/frames.h); every 10 ms the Teensy reads all
// 18 servos with one SYNC_READ, writes the clamped goals with one SYNC_WRITE and answers with a STATE frame.
// No valid frame for 200 ms: every torqued servo holds where it was (never limp), wheels stay off.
// RT STOP (console) ends it with torque off and latches until RT RESUME.
// ---------------------------------------------------------------------------

const uint32_t RT_TICK_US = 10000;
const int16_t RT_MAX_STEP = 60;           // display steps per 10 ms tick (5.3 degrees)
const uint16_t RT_DEFAULT_SPEED = 400;    // steps/s; 0 would mean "full speed" to the STS3215
const uint16_t RT_NECK_TORQUE = 800;      // 0..1000
const uint32_t RT_READ_TIMEOUT_US = 5000;

bool rtActive = false;
bool rtLatched = false;                   // RT STOP: frames ignored until RT RESUME
Watchdog rtWatch;
GroupState rtGroups[3];                   // right arm, left arm, neck: see src/rt/rt_logic.h
Targets rtT;
uint8_t rtApplied = 0;                    // torque flags in force (TF_TORQUE_R / TF_TORQUE_L / TF_NECK)
uint16_t rtArmTorqueSent = 0, rtGripTorqueSent = 0;
uint8_t rtRx[400];
size_t rtRxLen = 0;
bool rtRxOverflow = false;
uint32_t rtOk = 0, rtBad = 0, rtIgnored = 0, rtLastTickUs = 0, rtLoopMaxUs = 0;
uint16_t rtSeq = 0;
int32_t rtPos[RT_SERVOS];
bool rtPosOk[RT_SERVOS];
int16_t rtHold[RT_SERVOS];
int8_t rtLoad[RT_SERVOS];
uint8_t rtTemp[RT_SERVOS];
uint8_t rtVolt = 0;
JointLimit rtLim[RT_SERVOS];

int rtGroup(int i) { return i < 8 ? 0 : (i < 16 ? 1 : 2); }  // 0 right arm, 1 left arm, 2 neck
uint8_t rtGroupFlag(int g) { return g == 0 ? TF_TORQUE_R : (g == 1 ? TF_TORQUE_L : TF_NECK); }
uint8_t rtKeepFlag(int g) { return g == 0 ? TF_KEEP_R : (g == 1 ? TF_KEEP_L : TF_KEEP_N); }
int rtGroupFirst(int g) { return g == 0 ? 0 : (g == 1 ? 8 : 16); }
int rtGroupSize(int g) { return g == 2 ? 2 : 8; }
bool rtIsGrip(int i) { return i == 7 || i == 15; }

void rtLoadLimits() {
  for (int i = 0; i < RT_SERVOS; i++) {
    int16_t lo, hi;
    rangeLoad(RT_SERVO_IDS[i], &lo, &hi);
    rtLim[i] = {!(lo == 0 && hi == 4095) && lo <= hi, lo, hi};
  }
}

void rtStart() {
  rtActive = true;
  rtLoadLimits();
  // Console torque is inherited, not owned: those groups are held until the host asks for them (never dropped).
  bool armOn[2] = {armBySide('R')->torque, armBySide('L')->torque};
  for (int g = 0; g < 3; g++) rtGroups[g] = {g < 2 ? armOn[g] : false, false, false};
  rtApplied = (armOn[0] ? TF_TORQUE_R : 0) | (armOn[1] ? TF_TORQUE_L : 0);
  rtArmTorqueSent = rtGripTorqueSent = 0;
  Serial.println("RT start");
}

void rtPoll() {
  while (SerialUSB2.available()) {
    uint8_t c = SerialUSB2.read();
    if (c != 0) {
      if (rtRxLen < sizeof(rtRx)) rtRx[rtRxLen++] = c;
      else rtRxOverflow = true;
      continue;
    }
    uint8_t payload[RT_MAX_PAYLOAD];
    Targets t;
    size_t n = rtRxOverflow ? 0 : frame_unwrap(rtRx, rtRxLen, payload);
    rtRxLen = 0;
    rtRxOverflow = false;
    if (!n || !parse_targets(payload, n, &t)) { rtBad++; continue; }
    if (rtLatched) { rtIgnored++; continue; }
    rtT = t;
    rtOk++;
    rtWatch.frame(millis());
    if (!rtActive) rtStart();
  }
}

void rtReadAll() {
  HardwareSerial &s = *armBus();
  uint8_t req[32];
  size_t n = sync_read_request(RT_SERVO_IDS, RT_SERVOS, STS_ADDR_PRESENT, STS_PRESENT_LEN, req);
  while (s.available()) s.read();
  s.write(req, n);
  s.flush();
  uint8_t buf[400];
  size_t got = 0;
  const size_t want = n + RT_SERVOS * (6 + STS_PRESENT_LEN);  // the adapter may echo the request
  const size_t replies = RT_SERVOS * (6 + STS_PRESENT_LEN);
  size_t nextCheck = replies;
  elapsedMicros t;
  while (t < RT_READ_TIMEOUT_US && got < want && got < sizeof(buf)) {
    if (!s.available()) continue;
    buf[got++] = s.read();
    if (got >= nextCheck) {                       // the adapter may not echo: stop once all 18 replies are in
      nextCheck = got + 6 + STS_PRESENT_LEN;
      bool all = true;
      ServoStatus probe;
      for (int i = 0; i < RT_SERVOS && all; i++) all = parse_present_block(buf, got, RT_SERVO_IDS[i], &probe);
      if (all) break;
    }
  }
  for (int i = 0; i < RT_SERVOS; i++) {
    ServoStatus st;
    rtPosOk[i] = parse_present_block(buf, got, RT_SERVO_IDS[i], &st);
    if (!rtPosOk[i]) continue;
    rtPos[i] = st.pos_abs;
    rtLoad[i] = (int8_t)st.load_pct;
    rtTemp[i] = st.temp_c;
    if (st.volt_dv) rtVolt = st.volt_dv;
  }
}

void rtSetGroupTorque(int g, bool on) {
  HardwareSerial &s = *armBus();
  for (int i = 0; i < RT_SERVOS; i++) {
    if (rtGroup(i) != g) continue;
    uint8_t id = RT_SERVO_IDS[i];
    if (on) {
      if (!rtPosOk[i]) continue;                  // a servo that did not answer stays off
      if (g == 2) {
        const uint8_t lim[3] = {STS_REG_TORQUE_LIMIT, (uint8_t)(RT_NECK_TORQUE & 0xFF), (uint8_t)(RT_NECK_TORQUE >> 8)};
        busWrite(s, id, lim, 3);
      }
      armWriteGoal(s, id, rtPos[i], RT_DEFAULT_SPEED);   // goal = present first: torque on never jumps
      armSetTorque(s, id, true);
    } else {
      armSetTorque(s, id, false);
    }
  }
  if (g < 2) armBySide(g == 0 ? 'R' : 'L')->torque = on;
}

void rtWriteTorqueLimits() {
  if (rtT.arm_torque == rtArmTorqueSent && rtT.grip_torque == rtGripTorqueSent) return;
  HardwareSerial &s = *armBus();
  for (int i = 0; i < 16; i++) {
    uint16_t v = constrain(rtIsGrip(i) ? rtT.grip_torque : rtT.arm_torque, 100, 1000);
    const uint8_t lim[3] = {STS_REG_TORQUE_LIMIT, (uint8_t)(v & 0xFF), (uint8_t)(v >> 8)};
    busWrite(s, RT_SERVO_IDS[i], lim, 3);
  }
  rtArmTorqueSent = rtT.arm_torque;
  rtGripTorqueSent = rtT.grip_torque;
}

void rtTick() {
  rtReadAll();
  bool holding = rtWatch.holding(millis());
  bool useHold[3];
  for (int g = 0; g < 3; g++) {
    bool was = rtGroups[g].applied;
    GroupStep st = decide_group(rtGroups[g], rtT.flags & rtGroupFlag(g), rtT.flags & rtKeepFlag(g), holding);
    if (st.torque != was) rtSetGroupTorque(g, st.torque);
    if (st.capture) capture_hold(rtPos, rtHold, rtGroupFirst(g), rtGroupSize(g));
    useHold[g] = st.use_hold;
  }
  rtApplied = 0;
  for (int g = 0; g < 3; g++) if (rtGroups[g].applied) rtApplied |= rtGroupFlag(g);
  if (!holding) rtWriteTorqueLimits();
  rtDriveTick(holding);

  uint8_t ids[RT_SERVOS];
  int32_t goals[RT_SERVOS];
  uint16_t speeds[RT_SERVOS];
  uint8_t k = 0;
  bool busError = false;
  for (int i = 0; i < RT_SERVOS; i++) {
    if (!(rtApplied & rtGroupFlag(rtGroup(i)))) continue;
    if (!rtPosOk[i]) { busError = true; continue; }
    int16_t present = (int16_t)rt_mod4096(rtPos[i]);
    bool hold = useHold[rtGroup(i)] || !rtLim[i].known;   // a joint without a stored range only ever holds
    int16_t goal = hold ? hold_goal(rtHold[i], rtLim[i], present, RT_MAX_STEP)
                        : clamp_goal(rtT.goals[i], rtLim[i], present, RT_MAX_STEP);
    int32_t target;
    if (!display_to_multiturn(rtPos[i], goal, &target)) continue;
    uint16_t sp = rtGroup(i) == 2 ? rtT.neck_speed : (rtIsGrip(i) ? rtT.grip_speed : rtT.arm_speed);
    ids[k] = RT_SERVO_IDS[i];
    goals[k] = target;
    speeds[k] = sp ? sp : RT_DEFAULT_SPEED;
    k++;
  }
  if (k) {
    uint8_t pkt[200];
    size_t n = sync_write_goals(ids, goals, speeds, k, ARM_ACC, pkt);
    HardwareSerial &s = *armBus();
    s.write(pkt, n);
    s.flush();
  }

  State st{};
  st.seq = ++rtSeq;
  st.echo = rtT.seq;
  st.flags = SF_ACTIVE | (holding ? SF_HOLDING : 0) | (busError ? SF_BUS_ERROR : 0) | rtTakeDriveFlags() |
             (rtApplied & TF_TORQUE_R ? SF_TORQUE_R : 0) | (rtApplied & TF_TORQUE_L ? SF_TORQUE_L : 0) |
             (rtApplied & TF_NECK ? SF_NECK_TORQUE : 0);
  for (int i = 0; i < RT_SERVOS; i++) {
    st.present[i] = rtPosOk[i] ? (int16_t)rt_mod4096(rtPos[i]) : RT_NO_REPLY;
    st.load[i] = rtLoad[i];
    st.temp[i] = rtTemp[i];
  }
  st.enc[0] = encLeft.read();
  st.enc[1] = encRight.read();
  for (int j = 0; j < 4; j++) st.sonar_cm[j] = sonarState[j] == SONAR_OK ? (uint16_t)(sonarCm[j] + 0.5f) : 0xFFFF;
  st.volt_dv = rtVolt;
  uint8_t pl[RT_STATE_SIZE];
  pack_state(st, pl);
  uint8_t fr[RT_STATE_SIZE * 2 + 8];
  SerialUSB2.write(fr, frame_wrap(pl, RT_STATE_SIZE, fr));
}

void rtUpdate() {
  rtPoll();
  if (rtActive && micros() - rtLastTickUs >= RT_TICK_US) {
    rtLastTickUs = micros();
    rtTick();
  }
}

// Console: everything that moves or reconfigures servos is refused while realtime runs; reads still work.
bool rtRefuses(const char *c) {
  if (!rtActive) return false;
  if (strncmp(c, "ARM ", 4) == 0) return strstr(c, " STATE") == nullptr && strstr(c, " TORQUE OFF") == nullptr;
  const char *motion[] = {"SERVO ", "JOINT TEST", "BUS WRITE", "BUS SETID", "NECK RANGE"};
  for (const char *m : motion) if (strncmp(c, m, strlen(m)) == 0) return true;
  return strncmp(c, "MOTOR ", 6) == 0 && strcmp(c, "MOTOR STOP") != 0;
}

void rtStop() {
  rtWheelsOff();
  HardwareSerial &s = *armBus();
  const uint8_t off[] = {0xFF, 0xFF, 0xFE, 0x04, 0x03, STS_REG_TORQUE_ENABLE, 0x00, 0xD2};  // broadcast: all at once
  s.write(off, sizeof(off));
  s.flush();
  for (int g : {2, 0, 1}) rtSetGroupTorque(g, false);       // then each one, neck first, to read it back
  for (int g = 0; g < 3; g++) rtGroups[g] = {false, false, false};
  rtApplied = 0;
  rtActive = false;
  rtLatched = true;
  Serial.println("RT STOP: torque off, realtime ended; RT RESUME to accept frames again");
}

void rtStatus() {
  Serial.print("RT active=");     Serial.print(rtActive);
  Serial.print(" latched=");      Serial.print(rtLatched);
  Serial.print(" holding=");      Serial.print(rtActive && rtWatch.holding(millis()));
  Serial.print(" frames_ok=");    Serial.print(rtOk);
  Serial.print(" bad=");          Serial.print(rtBad);
  Serial.print(" ignored=");      Serial.print(rtIgnored);
  Serial.print(" torque=");       Serial.print(rtApplied);
  Serial.print(" loop_max_us=");  Serial.println(rtLoopMaxUs);
}

void neckRangeCmd(const char *args) {
  char which[8];
  int lo, hi;
  if (sscanf(args, "%7s %d %d", which, &lo, &hi) != 3 || lo < 0 || hi > 4095 || lo > hi ||
      (strcmp(which, "pan") != 0 && strcmp(which, "tilt") != 0)) {
    Serial.println("NECK RANGE refused: usage NECK RANGE <pan|tilt> <lo 0-4095> <hi>, lo <= hi");
    return;
  }
  uint8_t id = strcmp(which, "pan") == 0 ? 21 : 22;
  rangeSave(id, lo, hi);
  Serial.print("NECK RANGE ");  Serial.print(which);
  Serial.print(" id=");         Serial.print(id);
  Serial.print(" lo=");         Serial.print(lo);
  Serial.print(" hi=");         Serial.println(hi);
}

bool rtIsActive() { return rtActive; }

void rtResume() {
  rtLatched = false;
  Serial.println("RT RESUME: frames accepted again");
}

void rtNoteLoop(uint32_t us) {
  if (us > rtLoopMaxUs) rtLoopMaxUs = us;
}

uint32_t rtLoopMaxTake() {
  uint32_t v = rtLoopMaxUs;
  rtLoopMaxUs = 0;
  return v;
}

// ---------------------------------------------------------------------------
// Wheels in the realtime loop (phase 4): only with TF_DRIVE, not holding, and counts per wheel turn stored.
// ---------------------------------------------------------------------------
const float WHEEL_RADIUS_MM = 33.15f, TRACK_MM = 291.3f;   // the URDF's wheels
const float DRIVE_MAX_DUTY = 0.40f;
const int16_t DRIVE_V_MAX = 300, DRIVE_W_MAX = 1000;       // mm/s, mrad/s
const int16_t DRIVE_V_STEP = 5, DRIVE_W_STEP = 20;         // per 10 ms: 0.5 m/s^2, 2 rad/s^2
const int8_t WHEEL_DIR[2] = {1, 1};                        // check on blocks: forward must turn both wheels forward
const int DRIVE_EEPROM = 200;                              // magic 0xD5, u32 counts per wheel turn, checksum

uint32_t driveCountsPerRev = 0;
int16_t rtV = 0, rtW = 0;
int32_t rtEncPrev[2] = {0, 0};
bool rtEncPrimed = false;
uint8_t rtDriveFlags = 0;
SpeedPI rtPI[2] = {{0.002f, 0.02f, 0.0f, DRIVE_MAX_DUTY}, {0.002f, 0.02f, 0.0f, DRIVE_MAX_DUTY}};

void driveCalLoad() {
  uint8_t b[6];
  for (int i = 0; i < 6; i++) b[i] = EEPROM.read(DRIVE_EEPROM + i);
  uint8_t sum = (b[0] + b[1] + b[2] + b[3] + b[4]) & 0xFF;
  uint32_t c = b[1] | (b[2] << 8) | ((uint32_t)b[3] << 16) | ((uint32_t)b[4] << 24);
  driveCountsPerRev = (b[0] == 0xD5 && b[5] == sum && c >= 10 && c <= 1000000) ? c : 0;
}

void driveCalCmd(const char *args) {
  if (*args) {
    long c = atol(args);
    if (rtActive || c < 10 || c > 1000000) {
      Serial.println("DRIVE CAL refused: usage DRIVE CAL <counts per wheel turn 10-1000000>, not in realtime mode");
      return;
    }
    uint8_t b[6] = {0xD5, (uint8_t)(c & 0xFF), (uint8_t)(c >> 8), (uint8_t)(c >> 16), (uint8_t)(c >> 24), 0};
    b[5] = (b[0] + b[1] + b[2] + b[3] + b[4]) & 0xFF;
    for (int i = 0; i < 6; i++) EEPROM.update(DRIVE_EEPROM + i, b[i]);
    driveCalLoad();
  }
  Serial.print("DRIVE CAL counts_per_rev=");  Serial.println(driveCountsPerRev);
}

void rtWheelsOff() {
  for (Drive &d : drives) {
    d.duty = d.targetDuty = 0;
    driveApply(d);
    digitalWrite(d.en, LOW);
  }
  rtPI[0].reset();
  rtPI[1].reset();
  rtV = rtW = 0;
}

void rtDriveTick(bool holding) {
  int32_t e[2] = {encLeft.read(), encRight.read()};
  float meas[2] = {0.0f, 0.0f};
  if (rtEncPrimed) {
    for (int k = 0; k < 2; k++)
      meas[k] = WHEEL_DIR[k] * wheel_mm_s(e[k] - rtEncPrev[k], (float)driveCountsPerRev, WHEEL_RADIUS_MM, 0.01f);
  }
  rtEncPrev[0] = e[0];
  rtEncPrev[1] = e[1];
  rtEncPrimed = true;
  rtDriveFlags = 0;
  if (holding || !(rtT.flags & TF_DRIVE) || driveCountsPerRev == 0) {   // stop at once, no coasting ramp
    rtWheelsOff();
    return;
  }
  rtV = ramp(rtV, constrain(rtT.drive_v, -DRIVE_V_MAX, DRIVE_V_MAX), DRIVE_V_STEP);
  rtW = ramp(rtW, constrain(rtT.drive_w, -DRIVE_W_MAX, DRIVE_W_MAX), DRIVE_W_STEP);
  uint32_t now = millis();
  uint16_t cm[4];
  uint32_t age[4];
  for (int j = 0; j < 4; j++) {
    bool fresh = sonarState[j] == SONAR_OK || sonarState[j] == SONAR_FAR;   // FAR = nothing in range
    cm[j] = sonarState[j] == SONAR_OK ? (uint16_t)(sonarCm[j] + 0.5f) : 0xFFFF;
    age[j] = fresh ? now - sonarReadAt[j] : 100000;                         // silent sensor: never "clear"
  }
  int16_t v = stop_rule(rtV, cm, age, &rtDriveFlags);
  if (rtDriveFlags & (SF_STOP_FRONT | SF_STOP_BACK)) rtV = v;             // don't keep pushing against it
  float vl, vr;
  diff_drive(v, rtW, TRACK_MM, &vl, &vr);
  float target[2] = {vl, vr};
  for (int k = 0; k < 2; k++) {
    float duty = rtPI[k].step(target[k], meas[k], 0.01f);
    Drive &d = drives[k];
    d.duty = (int)(WHEEL_DIR[k] * duty * 4095.0f);
    digitalWrite(d.en, HIGH);
    driveApply(d);
  }
}

// The next ultrasonic to fire: while driving, only the pair facing the direction of travel.
uint8_t rtNextSonar(uint8_t i) {
  uint8_t mask = (rtActive && (rtT.flags & TF_DRIVE)) ? sonar_mask(rtV, rtW) : 0b1111;
  for (uint8_t k = 1; k <= 4; k++) {
    uint8_t j = (i + k) % 4;
    if (mask & (1 << j)) return j;
  }
  return (i + 1) % 4;
}

uint8_t rtTakeDriveFlags() { return rtDriveFlags; }
