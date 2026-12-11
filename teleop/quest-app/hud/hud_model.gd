## Pure view-model for the HUD: what each pill, bar and card says for a given state (copy from the mockup).
class_name HudModel
extends RefCounted

const ARMS_TEXT := {
	0: "Arms resting · limp", 1: "Arms unfolding", 2: "Arms: waiting for your hands", 3: "Arms waking up",
	4: "Arms follow hands", 5: "Arms folding", 6: "Arms holding", 7: "Arms locked (battery)",
}
const PAN_LIMIT := 90.0
const TILT_MIN := -15.0
const TILT_MAX := 30.0
const SECTORS := ["front", "front-left", "left", "back-left", "back", "back-right", "right", "front-right"]


static func pills(s: Dictionary, rtt_ms: float) -> Array:
	if s.is_empty() or rtt_ms < 0:
		return [{"text": "no link", "tone": "muted"}]
	var mode: int = s.get("mode", 0)
	var out := []
	if int(s.get("flags", 0)) & 128:   # S_STOPPED: someone held the robot's screen
		out.append({"text": "Stopped on the robot", "tone": "rec"})
	out.append({"text": "Simulator", "tone": "muted"} if int(s.get("flags", 0)) & 4 else {"text": "Robot", "tone": "arms"})
	var rec := rec_pill(s)
	if not rec.is_empty():
		out.append(rec)
	out.append({"text": "Neck follows head", "tone": "live"} if s.get("neck_follow", 0) else
		{"text": "Neck holding", "tone": "muted"})
	out.append({"text": ARMS_TEXT.get(mode, "Arms ?"), "tone": "muted" if mode == 0 else "arms"})
	var pct: int = s.get("battery_pct", 255)
	out.append({"text": "battery ?" if pct == 255 else "%d%%" % pct, "tone": "plain"})
	out.append({"text": "%d ms" % int(rtt_ms), "tone": "plain"})
	return out


## The drive gear teleopd reports in the state flags, bits 8-9 (0: none, an older teleopd).
static func gear(s: Dictionary) -> int:
	return (int(s.get("flags", 0)) >> 8) & 3


static func gear_text(g: int) -> String:
	return "G%d" % g if g > 0 else ""


## Right-controller pulses for a gear change: N short pulses for gear N; none for the first state or an unknown gear.
static func gear_pulses(prev: int, now: int) -> int:
	return now if prev > 0 and now > 0 and now != prev else 0


## The raw stick values the headset reads (shown on the drive card: if they stay at 0, the sticks are not read).
static func stick_text(l: Vector2, r: Vector2) -> String:
	return "sticks  L %+.2f %+.2f   R %+.2f %+.2f" % [l.x, l.y, r.x, r.y]


static func clock(seconds: float) -> String:
	var t := int(seconds)
	return "%d:%02d" % [t / 60, t % 60]


static func rec_pill(s: Dictionary) -> Dictionary:
	match int(s.get("rec_state", 0)):
		1:
			return {"text": "REC " + clock(s.get("rec_seconds", 0.0)), "tone": "rec"}
		2:
			return {"text": "Save or discard? " + clock(s.get("rec_seconds", 0.0)), "tone": "rec"}
	if int(s.get("rec_saving", 0)) > 0:
		return {"text": "Saving %d" % int(s.rec_saving), "tone": "plain"}
	return {}


static func _min_range(r: PackedInt32Array, deg: int, half: int) -> float:
	var best := INF
	for k in range(deg - half, deg + half + 1):
		var v := r[posmod(k, 360)]
		if v > 0:
			best = minf(best, v / 1000.0)
	return best


static func lidar_bars(r: PackedInt32Array, n := 72) -> Array:
	var out := []
	var step := 360 / n
	for i in n:
		var d := _min_range(r, 180 - i * step, step / 2) if r.size() == 360 else INF
		var tone := "near" if d < 0.6 else ("mid" if d < 1.2 else "far")
		out.append({"h01": clampf((3.4 - d) / 3.0, 0.05, 1.0) if d < INF else 0.05, "tone": tone, "m": d})
	return out


static func neck_dot(pan: float, tilt: float) -> Vector2:
	var p := rad_to_deg(pan)
	var t := rad_to_deg(tilt)
	return Vector2(clampf((PAN_LIMIT - p) / (2.0 * PAN_LIMIT), 0, 1), clampf((TILT_MAX - t) / (TILT_MAX - TILT_MIN), 0, 1))


static func sector(bearing_deg: float) -> String:
	return SECTORS[posmod(int(round(bearing_deg / 45.0)), 8)]


static func closest(r: PackedInt32Array) -> Dictionary:
	var best := INF
	var at := 0
	for i in r.size():
		if r[i] > 0 and r[i] < best:
			best = r[i]
			at = i
	if best == INF:
		return {"m": INF, "bearing_deg": 0, "text": ""}
	var m := best / 1000.0
	return {"m": m, "bearing_deg": at, "text": "Closest %.2f m · %s" % [m, sector(at)]}
