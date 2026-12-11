// ---------------------------------------------------------------------------
// Temperature and humidity: the DHT22 (AM2302) on pin 19 (inventory pin map, log 072), read without blocking.
//
// The usual DHT libraries busy-wait about 5 ms with interrupts off for every read, which would stall the 10 ms
// realtime tick (rt_link.ino) every 2 s. Here nothing waits:
//   1. every 2.5 s the loop pulls the line low (the start signal),
//   2. a one-shot IntervalTimer lets it go 1.1 ms later,
//   3. a CHANGE interrupt timestamps the reply's ~84 edges,
//   4. 8 ms later the loop decodes them (src/dht22.h, host-tested).
// The timer holds a PIT channel only for those 1.1 ms; the Teensy has four (Servo and rtBeatTimer use the others).
//
// Console: CLIMATE -> "CLIMATE temp_c=21.4 rh=48.3 age_ms=812 ok=120 fail=2 last=ok"
//          (temp_c=none rh=none age_ms=none until the first good read).
// ROS: /teensy/air_temperature and /teensy/humidity, published with the heartbeat while a reading is fresh.
// ---------------------------------------------------------------------------

const uint8_t DHT_PIN = 19;
const uint32_t DHT_PERIOD_MS = 2500;       // the sensor needs at least 2 s between reads
const uint32_t DHT_START_LOW_US = 1100;    // start signal: at least 1 ms low
const uint32_t DHT_LISTEN_MS = 8;          // a whole reply takes about 5 ms
const uint32_t DHT_STARTING_GIVE_UP_MS = 50;
const uint32_t DHT_FRESH_MS = 10000;       // older than this is not published
const uint8_t DHT_MAX_EDGES = 100;

enum DhtPhase : uint8_t { DHT_IDLE, DHT_STARTING, DHT_LISTENING };
volatile uint8_t dhtPhase = DHT_IDLE;
volatile uint32_t dhtListenAt = 0;
volatile uint32_t dhtEdgeUs[DHT_MAX_EDGES];
volatile uint8_t dhtEdgeLevel[DHT_MAX_EDGES];
volatile uint8_t dhtEdgeN = 0;
IntervalTimer dhtStartTimer;
uint32_t dhtStartAt = 0;

float dhtTempC = 0, dhtRh = 0;
uint32_t dhtReadAt = 0;                    // millis of the last good reading; 0 = none yet
uint32_t dhtOk = 0, dhtFail = 0;
uint8_t dhtLast = DHT22_NOT_READ;          // a Dht22Result

void dhtEdgeIsr() {
  if (dhtPhase != DHT_LISTENING) return;   // our own start pulse also makes edges: ignored
  uint8_t n = dhtEdgeN;
  if (n >= DHT_MAX_EDGES) return;
  dhtEdgeUs[n] = micros();
  dhtEdgeLevel[n] = digitalReadFast(DHT_PIN);
  dhtEdgeN = n + 1;
}

// From the timer, 1.1 ms after the start pulse began.
void dhtRelease() {
  dhtStartTimer.end();
  dhtEdgeN = 0;
  dhtListenAt = millis();
  dhtPhase = DHT_LISTENING;
  pinMode(DHT_PIN, INPUT_PULLUP);          // let go: the module's pull-up lifts the line, the sensor answers 20-40 µs later
}

void dhtNote(Dht22Result r, float t, float h, uint32_t now) {
  dhtLast = r;
  if (r == DHT22_OK) {
    dhtTempC = t;
    dhtRh = h;
    dhtReadAt = now ? now : 1;
    dhtOk++;
  } else {
    dhtFail++;
  }
}

void climateSetup() {
  pinMode(DHT_PIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(DHT_PIN), dhtEdgeIsr, CHANGE);
  dhtStartAt = millis();                   // first read 2.5 s after boot: the sensor wants about 1 s to wake up
}

void climateUpdate() {
  uint32_t now = millis();

  if (dhtPhase == DHT_IDLE) {
    if (now - dhtStartAt < DHT_PERIOD_MS) return;
    dhtStartAt = now;
    dhtPhase = DHT_STARTING;
    pinMode(DHT_PIN, OUTPUT);
    digitalWriteFast(DHT_PIN, LOW);
    if (!dhtStartTimer.begin(dhtRelease, DHT_START_LOW_US)) {   // no free PIT channel: skip this round
      pinMode(DHT_PIN, INPUT_PULLUP);
      dhtPhase = DHT_IDLE;
      dhtNote(DHT22_NO_TIMER, 0, 0, now);
    }
    return;
  }

  if (dhtPhase == DHT_STARTING) {          // the timer should have let go after 1.1 ms
    if (now - dhtStartAt < DHT_STARTING_GIVE_UP_MS) return;
    noInterrupts();
    bool stuck = dhtPhase == DHT_STARTING;
    if (stuck) dhtPhase = DHT_IDLE;
    interrupts();
    if (stuck) {
      dhtStartTimer.end();
      pinMode(DHT_PIN, INPUT_PULLUP);
      dhtNote(DHT22_NO_TIMER, 0, 0, now);
    }
    return;
  }

  // Listening: give the reply its time, then decode what the interrupt caught.
  if (now - dhtListenAt < DHT_LISTEN_MS) return;
  uint32_t us[DHT_MAX_EDGES];
  uint8_t level[DHT_MAX_EDGES];
  noInterrupts();
  dhtPhase = DHT_IDLE;
  uint8_t n = dhtEdgeN;
  for (uint8_t i = 0; i < n; i++) { us[i] = dhtEdgeUs[i]; level[i] = dhtEdgeLevel[i]; }
  interrupts();
  float t = 0, h = 0;
  Dht22Result r = dht22Decode(us, level, n, &t, &h);
  dhtNote(r, t, h, now);
}

// The latest good reading, if it is fresh enough to act on.
bool climateFresh(float *tempC, float *rh) {
  if (!dhtReadAt || millis() - dhtReadAt > DHT_FRESH_MS) return false;
  *tempC = dhtTempC;
  *rh = dhtRh;
  return true;
}

void sendClimate() {
  Serial.print("CLIMATE temp_c=");
  if (dhtReadAt) {
    Serial.print(dhtTempC, 1);
    Serial.print(" rh=");      Serial.print(dhtRh, 1);
    Serial.print(" age_ms=");  Serial.print(millis() - dhtReadAt);
  } else {
    Serial.print("none rh=none age_ms=none");
  }
  Serial.print(" ok=");        Serial.print(dhtOk);
  Serial.print(" fail=");      Serial.print(dhtFail);
  Serial.print(" last=");      Serial.print(dht22ResultName((Dht22Result)dhtLast));
  Serial.println();
}
