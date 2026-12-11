extends RefCounted


func _texts(pills: Array) -> Array:
	return pills.map(func(p): return p.text)


func test_pills_following() -> void:
	var p := HudModel.pills({"mode": 4, "neck_follow": 1, "battery_pct": 94, "flags": 0}, 18.4)
	T.eq(_texts(p), ["Robot", "Neck follows head", "Arms follow hands", "94%", "18 ms"], "texts")
	T.eq(p[1].tone, "live", "neck tone")
	T.eq(p[2].tone, "arms", "arms tone")


func test_pills_resting() -> void:
	var p := HudModel.pills({"mode": 0, "neck_follow": 0, "battery_pct": 255, "flags": 4}, 30.0)
	T.eq(_texts(p), ["Simulator", "Neck holding", "Arms resting · limp", "battery ?", "30 ms"], "texts")
	T.eq(p[0].tone, "muted", "simulator is muted")
	T.eq(p[2].tone, "muted", "limp is muted")


func test_pills_no_link() -> void:
	T.eq(_texts(HudModel.pills({}, -1.0)), ["no link"], "only the link pill")


func test_lidar_bar_order() -> void:
	var r := PackedInt32Array()
	r.resize(360)
	r[90] = 400  # an obstacle 0.4 m to the left
	var bars := HudModel.lidar_bars(r)
	T.eq(bars.size(), 72, "count")
	var best := 0
	for i in bars.size():
		if bars[i].h01 > bars[best].h01:
			best = i
	T.eq(best, 18, "left is a quarter of the way across")
	T.near(bars[18].h01, 1.0, 1e-6, "0.4 m is a full bar")


func test_lidar_tones() -> void:
	var r := PackedInt32Array()
	r.resize(360)
	r[0] = 500
	r[180] = 1000
	r[270] = 2000
	var bars := HudModel.lidar_bars(r)
	T.eq(bars[36].tone, "near", "front 0.5 m")
	T.eq(bars[0].tone, "mid", "back 1.0 m")
	T.eq(bars[54].tone, "far", "right 2.0 m")


func test_neck_dot_limits() -> void:
	T.ok(HudModel.neck_dot(deg_to_rad(90), deg_to_rad(30)).is_equal_approx(Vector2(0, 0)), "top-left corner")
	var c := HudModel.neck_dot(0.0, 0.0)
	T.near(c.x, 0.5, 1e-6, "centre x")
	T.near(c.y, 30.0 / 45.0, 1e-6, "centre y")


func test_closest_text() -> void:
	var r := PackedInt32Array()
	r.resize(360)
	r[35] = 420
	r[200] = 900
	var c := HudModel.closest(r)
	T.near(c.m, 0.42, 1e-6, "metres")
	T.eq(c.text, "Closest 0.42 m · front-left", "text")
	var none := PackedInt32Array()
	none.resize(360)
	T.eq(HudModel.closest(none).text, "", "nothing seen")


func test_pills_recording() -> void:
	var p := HudModel.pills({"mode": 4, "neck_follow": 1, "battery_pct": 94, "flags": 0, "rec_state": 1,
		"rec_seconds": 75.4}, 18.0)
	T.eq(p[1].text, "REC 1:15", "recording pill second, minutes:seconds")
	T.eq(p[1].tone, "rec", "red")
	p = HudModel.pills({"mode": 0, "flags": 0, "rec_state": 2, "rec_seconds": 9.0}, 18.0)
	T.eq(p[1].text, "Save or discard? 0:09", "pending")
	p = HudModel.pills({"mode": 0, "flags": 0, "rec_state": 0, "rec_saving": 2}, 18.0)
	T.eq(p[1].text, "Saving 2", "encodes still running")
	T.eq(p[1].tone, "plain", "saving is plain")


func test_stopped_on_the_robot_pill() -> void:
	var p := HudModel.pills({"mode": 0, "flags": 128, "battery_pct": 90}, 20.0)
	T.eq(p[0].text, "Stopped on the robot", "first pill")
	T.eq(p[0].tone, "rec", "red")


func test_stick_readout() -> void:
	T.eq(HudModel.stick_text(Vector2(0.0, 0.0), Vector2(0.05, -0.93)), "sticks  L +0.00 +0.00   R +0.05 -0.93",
		"what the headset reads")


func test_gear_from_the_state_flags() -> void:
	T.eq(HudModel.gear({"flags": 0x200 | 128 | 4}), 2, "bits 8-9")
	T.eq(HudModel.gear({"flags": 128}), 0, "an older teleopd: no gear")
	T.eq(HudModel.gear({}), 0, "no state yet")
	T.eq(HudModel.gear_text(3), "G3", "drive card")
	T.eq(HudModel.gear_text(0), "", "unknown: nothing shown")


func test_gear_pulses_on_a_change_only() -> void:
	T.eq(HudModel.gear_pulses(1, 2), 2, "gear 2: two pulses")
	T.eq(HudModel.gear_pulses(3, 1), 1, "back to gear 1: one pulse")
	T.eq(HudModel.gear_pulses(2, 2), 0, "no change")
	T.eq(HudModel.gear_pulses(0, 1), 0, "the first state after connecting: no buzz")
	T.eq(HudModel.gear_pulses(2, 0), 0, "lost the gear")
