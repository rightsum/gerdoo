## Driving with obstacle warnings (mockup board 5): edge glow on the side of the obstacle, a banner, a top-down
## view of the 4 ultrasonic cones and the LiDAR, parking-sensor beeps and a buzz in the controller on that side.
## Only while the wheels are commanded (teleopd reports CLEAR otherwise).
class_name DriveWarn
extends Node3D

const SIDE_NAMES := {1: "front-left", 2: "front-right", 3: "back-left", 4: "back-right"}
const TONE_HZ := 1200.0
const BEEP_S := 0.06

@export var link: RobotLink
@export var input: InputReader
@export var head_patch: HeadPatch
@export var hud: Hud

var _glow := {}
var _banner: HudPanel
var _banner_label: Label
var _topdown: HudPanel
var _td: TopDown
var _readout: Label
var _player := AudioStreamPlayer.new()
var _playback: AudioStreamGeneratorPlayback
var _phase := 0.0
var _beep_left := 0.0
var _since_beep := 0.0
var _since_buzz := 0.0


static func beep_interval(level: int) -> float:
	return [0.0, 0.5, 0.15, -1.0][clampi(level, 0, 3)]


static func haptic(level: int, side: int) -> Dictionary:
	if level < 2:
		return {"hand": "", "amp": 0.0}
	var hand := "left" if side in [1, 3] else ("right" if side in [2, 4] else "both")
	return {"hand": hand, "amp": 0.6 if level == 2 else 1.0}


static func glow_edge(side: int) -> String:
	return "left" if side in [1, 3] else ("right" if side in [2, 4] else "")


static func banner(level: int, side: int, nearest_cm: int, lidar_sees: bool) -> String:
	if level == 0:
		return ""
	var low := side in [1, 2, 3, 4] and not lidar_sees
	var where: String = SIDE_NAMES.get(side, "nearby")
	var text := "%sobstacle %s · %d cm%s" % ["low " if low else "", where, nearest_cm, " · ultrasonic only" if low else ""]
	if level == 3:
		return "Stopped: " + text
	return text[0].to_upper() + text.substr(1)


class TopDown extends Control:
	var sonar_cm := [0xFFFF, 0xFFFF, 0xFFFF, 0xFFFF]
	var lidar := PackedInt32Array()

	func _col(cm: int) -> Color:
		return UI.RED if cm < 30 else (UI.AMBER if cm < 60 else Color(UI.MUTED, 0.5))

	func _draw() -> void:
		var c := Vector2(size.x / 2, size.y / 2)
		var k := minf(size.x, size.y) / 2.6  # px per metre, 1.3 m to the edge
		for i in range(0, lidar.size(), 3):
			if lidar[i] > 0 and lidar[i] < 1300:
				var b := deg_to_rad(i)
				draw_circle(c + Vector2(-sin(b), -cos(b)) * lidar[i] / 1000.0 * k, 2.5, Color(UI.CYAN, 0.6))
		var cones := [[Vector2(-0.09, -0.12), 0.0], [Vector2(0.09, -0.12), 0.0], [Vector2(-0.09, 0.12), PI],
			[Vector2(0.09, 0.12), PI]]
		for i in 4:
			var o: Vector2 = c + cones[i][0] * k
			var d := minf(sonar_cm[i], 120) / 100.0 * k
			var a: float = cones[i][1]
			var tip_l := o + Vector2(-sin(a - 0.26), -cos(a - 0.26)) * maxf(d, 6.0)
			var tip_r := o + Vector2(-sin(a + 0.26), -cos(a + 0.26)) * maxf(d, 6.0)
			draw_colored_polygon(PackedVector2Array([o, tip_l, tip_r]), Color(_col(sonar_cm[i]), 0.35))
		draw_circle(c, 0.13 * k, Color("#1d222b"))
		draw_arc(c, 0.13 * k, 0, TAU, 32, UI.TEXT, 2.0)
		draw_colored_polygon(PackedVector2Array([c + Vector2(0, -0.13 * k), c + Vector2(-7, -0.13 * k + 12),
			c + Vector2(7, -0.13 * k + 12)]), UI.TEXT)


func _ready() -> void:
	if head_patch:
		var w := 2.0 * head_patch.radius * tan(deg_to_rad(head_patch.hfov_deg) / 2.0)
		var h := w / head_patch.aspect
		for edge in ["left", "right"]:
			var m := MeshInstance3D.new()
			var q := QuadMesh.new()
			q.size = Vector2(w * 0.3, h)
			m.mesh = q
			var mat := ShaderMaterial.new()
			mat.shader = preload("res://hud/edge_glow.gdshader")
			mat.set_shader_parameter("from_left", edge == "left")
			m.material_override = mat
			m.position = Vector3((-1 if edge == "left" else 1) * w * 0.35, 0, 0.002)
			m.visible = false
			head_patch.quad.add_child(m)
			_glow[edge] = m
	_banner = HudPanel.new(1.0, 0.08)
	_banner.transform = HudPanel.placement(0.0, 14.5, 1.9)
	_banner_label = _banner.fill(UI.label("", 30, UI.TEXT, true))
	_banner_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_banner_label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_topdown = HudPanel.new(1.0, 0.24)
	_topdown.transform = HudPanel.placement(0.0, -37.0)
	var row := _topdown.fill(HBoxContainer.new())
	_td = TopDown.new()
	_td.custom_minimum_size = Vector2(300, 190)
	row.add_child(_td)
	var col := VBoxContainer.new()
	col.add_child(UI.caps("Around the robot · LiDAR + 4 ultrasonic"))
	_readout = UI.label("", 28)
	col.add_child(_readout)
	col.add_child(UI.para("Amber under 60 cm: beeps, speed capped. Red under 30 cm: fast beeps, buzz. Stops at 15 cm; reverse works.", 460))
	row.add_child(col)
	if hud:
		hud.add_child(_banner)
		hud.add_child(_topdown)
	var gen := AudioStreamGenerator.new()
	gen.mix_rate = 22050.0
	gen.buffer_length = 0.1
	_player.stream = gen
	add_child(_player)
	_player.play()
	_playback = _player.get_stream_playback()


func _fmt(cm: int) -> String:
	return "—" if cm == 0xFFFF else ("> 2 m" if cm > 200 else ("%d cm" % cm if cm < 100 else "%.2f m" % (cm / 100.0)))


func _process(delta: float) -> void:
	var s: Dictionary = link.last_state if link else {}
	var level: int = s.get("assist_level", 0)
	var side: int = s.get("assist_side", 0)
	var driving := not s.is_empty() and (absf(s.drive_v) > 0.005 or absf(s.drive_w) > 0.02 or level > 0)
	for edge in _glow:
		_glow[edge].visible = level >= 2 and glow_edge(side) == edge
	var nearest := 0
	if side in [1, 2, 3, 4]:
		nearest = s.sonar_cm[side - 1]
	elif side == 5:
		nearest = s.lidar_min_cm
	var lidar_sees: bool = not s.is_empty() and s.lidar_min_cm <= nearest + 15
	_banner_label.text = banner(level, side, nearest, lidar_sees) if not s.is_empty() else ""
	_banner_label.add_theme_color_override("font_color", UI.AMBER if level == 1 else UI.RED)
	_banner.visible = _banner_label.text != ""
	_topdown.visible = driving
	if driving:
		_td.sonar_cm = s.sonar_cm
		_td.lidar = hud.lidar if hud else PackedInt32Array()
		_td.queue_redraw()
		_readout.text = "FL %s   FR %s   BL %s   BR %s" % [_fmt(s.sonar_cm[0]), _fmt(s.sonar_cm[1]), _fmt(s.sonar_cm[2]),
			_fmt(s.sonar_cm[3])]
	_audio(delta, beep_interval(level) if driving else 0.0)
	_since_buzz += delta
	if driving and _since_buzz >= 0.1 and input:
		_since_buzz = 0.0
		var h := haptic(level, side)
		if h.hand in ["left", "both"]:
			input.pulse("left", h.amp, 0.08)
		if h.hand in ["right", "both"]:
			input.pulse("right", h.amp, 0.08)


func _audio(delta: float, interval: float) -> void:
	if _playback == null:
		return
	_since_beep += delta
	if interval < 0:
		_beep_left = 0.2
	elif interval > 0 and _since_beep >= interval:
		_since_beep = 0.0
		_beep_left = BEEP_S
	var n := _playback.get_frames_available()
	var step := TONE_HZ / 22050.0
	for i in n:
		var v := 0.0
		if _beep_left > 0.0:
			v = 0.25 * sin(_phase * TAU)
			_beep_left -= 1.0 / 22050.0
		_phase = fmod(_phase + step, 1.0)
		_playback.push_frame(Vector2(v, v))
