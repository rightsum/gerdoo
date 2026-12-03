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
bool rtWasHolding = false;
Watchdog rtWatch;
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
  rtApplied = (armBySide('R')->torque ? TF_TORQUE_R : 0) | (armBySide('L')->torque ? TF_TORQUE_L : 0);
  rtArmTorqueSent = rtGripTorqueSent = 0;
  rtWasHolding = false;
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
  elapsedMicros t;
  while (t < RT_READ_TIMEOUT_US && got < want && got < sizeof(buf)) {
    if (s.available()) buf[got++] = s.read();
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
      rtHold[i] = (int16_t)rt_mod4096(rtPos[i]);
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
  if (holding && !rtWasHolding) {                 // capture once: re-commanding "present" every tick would sag
    for (int i = 0; i < RT_SERVOS; i++) if (rtPosOk[i]) rtHold[i] = (int16_t)rt_mod4096(rtPos[i]);
  }
  rtWasHolding = holding;
  uint8_t want = holding ? rtApplied : (rtT.flags & (TF_TORQUE_R | TF_TORQUE_L | TF_NECK));
  for (int g = 0; g < 3; g++) {
    uint8_t f = rtGroupFlag(g);
    if ((want & f) != (rtApplied & f)) {
      rtSetGroupTorque(g, want & f);
      rtApplied ^= f;
    }
  }
  if (!holding) rtWriteTorqueLimits();

  uint8_t ids[RT_SERVOS];
  int32_t goals[RT_SERVOS];
  uint16_t speeds[RT_SERVOS];
  uint8_t k = 0;
  bool busError = false;
  for (int i = 0; i < RT_SERVOS; i++) {
    if (!(rtApplied & rtGroupFlag(rtGroup(i)))) continue;
    if (!rtPosOk[i]) { busError = true; continue; }
    int16_t present = (int16_t)rt_mod4096(rtPos[i]);
    int16_t goal = holding ? rtHold[i] : clamp_goal(rtT.goals[i], rtLim[i], present, RT_MAX_STEP);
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
  st.flags = SF_ACTIVE | (holding ? SF_HOLDING : 0) | (busError ? SF_BUS_ERROR : 0) |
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
  if (strncmp(c, "ARM ", 4) == 0) return strstr(c, " STATE") == nullptr;
  const char *motion[] = {"SERVO ", "JOINT TEST", "BUS WRITE", "BUS SETID", "NECK RANGE"};
  for (const char *m : motion) if (strncmp(c, m, strlen(m)) == 0) return true;
  return strncmp(c, "MOTOR ", 6) == 0 && strcmp(c, "MOTOR STOP") != 0;
}

void rtStop() {
  for (int g = 0; g < 3; g++) rtSetGroupTorque(g, false);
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
