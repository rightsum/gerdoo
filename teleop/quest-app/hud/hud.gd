## The look-mode HUD from the mockup: status pills on top, notifications and the menu list on the left, neck /
## drive / arms cards and a small robot twin on the right, the LiDAR strip and controller hints at the bottom.
## Everything is pinned to the operator's rest frame (state op_rest_pos / op_rest_yaw), never to the face.
class_name Hud
extends Node3D

const NOTE_S := 10.0
const WARN_WORDS := ["lost", "low", "hold", "Emergency", "°C", "locked", "folding", "off"]

@export var camera: XRCamera3D
@export var link: RobotLink
@export var input: InputReader

var state := {}
var lidar := PackedInt32Array()
var notes: Array = []
var twin: RobotTwin
var _panels: Array[HudPanel] = []
var _pills: HBoxContainer
var _notes_box: VBoxContainer
var _neck: NeckBox
var _neck_text: Label
var _drive_caps: Label
var _drive_v: Label
var _drive_sub: Label
var _arms_title: Label
var _arms_body: Label
var _strip: LidarStrip
var _closest: Label
var _hint_l: Label
var _hint_r: Label
var _refresh := 0.0
var _gear := 0             # the last gear teleopd reported (0: none yet)
var _pulses_left := 0      # gear change: N short pulses on the right controller for gear N
var _pulse_wait := 0.0
var _placed := false


class NeckBox extends Control:
	var dot := Vector2(0.5, 0.667)
	var ring := Vector2(0.5, 0.667)

	func _draw() -> void:
		var r := Rect2(Vector2.ZERO, size)
		draw_rect(r, Color(1, 1, 1, 0.03))
		draw_rect(r, Color(1, 1, 1, 0.16), false, 2.0)
		draw_line(Vector2(size.x / 2, 0), Vector2(size.x / 2, size.y), Color(1, 1, 1, 0.12), 2.0)
		draw_line(Vector2(0, size.y * 30.0 / 45.0), Vector2(size.x, size.y * 30.0 / 45.0), Color(1, 1, 1, 0.12), 2.0)
		draw_arc(ring * size, 16, 0, TAU, 32, UI.CYAN, 4.0)
		draw_circle(dot * size, 10, UI.TEXT)


class LidarStrip extends Control:
	var bars: Array = []

	func _draw() -> void:
		if bars.is_empty():
			return
		var w := size.x / bars.size()
		for i in bars.size():
			var b: Dictionary = bars[i]
			var h: float = b.h01 * size.y
			var c := UI.AMBER if b.tone == "near" else (Color("#7E93AA") if b.tone == "mid" else Color(UI.CYAN, 0.45))
			draw_rect(Rect2(i * w + 1, size.y - h, w - 3, h), c)
		draw_line(Vector2(size.x / 2, 0), Vector2(size.x / 2, size.y), Color(1, 1, 1, 0.4), 3.0)


func _panel(w: float, h: float, yaw: float, elev: float) -> HudPanel:
	var p := HudPanel.new(w, h)
	add_child(p)
	p.place(yaw, elev)
	_panels.append(p)
	return p


func _fill(p: HudPanel, c: Control) -> Control:
	return p.fill(c)


func _ready() -> void:
	# top pills
	_pills = _fill(_panel(1.5, 0.1, 0, 22), HBoxContainer.new())
	_pills.alignment = BoxContainer.ALIGNMENT_CENTER
	_pills.add_theme_constant_override("separation", 14)
	# left: notifications + menu list
	var lv: VBoxContainer = _fill(_panel(0.6, 1.0, 42, 3), VBoxContainer.new())
	lv.add_theme_constant_override("separation", 12)
	lv.add_child(UI.caps("Notifications"))
	_notes_box = VBoxContainer.new()
	_notes_box.add_theme_constant_override("separation", 10)
	lv.add_child(_notes_box)
	var spacer := Control.new()
	spacer.size_flags_vertical = Control.SIZE_EXPAND_FILL
	lv.add_child(spacer)
	lv.add_child(UI.caps("Menu · press Y"))
	var menu := UI.card()
	for item in ["Arms", "Neck & camera", "Drive", "Recording", "Face & mood", "Lights", "Reactor screen", "Voice",
			"Audio", "Battery"]:
		menu[1].add_child(UI.label(item + "  ›", 26, UI.SOFT))
	lv.add_child(menu[0])
	# right: neck, drive, arms
	var rv: VBoxContainer = _fill(_panel(0.6, 1.0, -42, 3), VBoxContainer.new())
	rv.add_theme_constant_override("separation", 12)
	var neck := UI.card()
	neck[1].add_child(UI.caps("Neck   ·   A = on/off"))
	_neck = NeckBox.new()
	_neck.custom_minimum_size = Vector2(420, 120)
	neck[1].add_child(_neck)
	_neck_text = UI.label("", 26, UI.SOFT)
	neck[1].add_child(_neck_text)
	neck[1].add_child(UI.para("Ring: your head. Dot: robot neck. Box: pan ±90°, tilt −15° to +30°.", 420))
	rv.add_child(neck[0])
	var drive := UI.card()
	_drive_caps = UI.caps("Drive")
	drive[1].add_child(_drive_caps)
	_drive_v = UI.label("0.00 m/s", 44)
	drive[1].add_child(_drive_v)
	_drive_sub = UI.label("", 24, UI.SOFT)
	drive[1].add_child(_drive_sub)
	rv.add_child(drive[0])
	var arms := UI.card()
	arms[1].add_child(UI.caps("Arms"))
	_arms_title = UI.label("", 30, UI.TEXT, true)
	arms[1].add_child(_arms_title)
	_arms_body = UI.para("", 420)
	arms[1].add_child(_arms_body)
	rv.add_child(arms[0])
	# bottom: lidar strip
	var lc := UI.card()
	_fill(_panel(1.5, 0.2, 0, -24), lc[0])
	var head := HBoxContainer.new()
	var t := UI.caps("LiDAR · 360° around the robot")
	t.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(t)
	_closest = UI.label("", 26, UI.AMBER, true)
	head.add_child(_closest)
	lc[1].add_child(head)
	_strip = LidarStrip.new()
	_strip.custom_minimum_size = Vector2(0, 60)
	lc[1].add_child(_strip)
	var marks := HBoxContainer.new()
	for m in ["BACK", "LEFT", "FRONT", "RIGHT", "BACK"]:
		var l := UI.label(m, 20, UI.LABEL)
		l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		marks.add_child(l)
	lc[1].add_child(marks)
	# hints
	var hb: HBoxContainer = _fill(_panel(1.5, 0.08, 0, -31), HBoxContainer.new())
	_hint_l = UI.label("", 24, UI.SOFT)
	_hint_l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_hint_r = UI.label("", 24, UI.SOFT)
	_hint_r.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	hb.add_child(_hint_l)
	hb.add_child(_hint_r)
	# small twin under the right panel, facing the operator
	twin = RobotTwin.new()
	twin.build(RigFK.load_default())
	twin.scale = Vector3.ONE * 0.4
	var y := deg_to_rad(-30.0)
	twin.position = Vector3(-sin(y), 0.0, -cos(y)) * 1.0 + Vector3(0, -0.55, 0)
	twin.rotation.y = y + PI
	add_child(twin)
	if link:
		link.state_received.connect(_on_state)
		link.note_received.connect(func(_id, text): add_note(text))
		link.lidar_received.connect(func(r): lidar = r)
	_update()


func _on_state(s: Dictionary) -> void:
	state = s
	var g := HudModel.gear(s)
	var n := HudModel.gear_pulses(_gear, g)
	if n > 0:
		_pulses_left = n
		_pulse_wait = 0.0
	_gear = g


func add_note(text: String) -> void:
	notes.push_front({"text": text, "t": Time.get_ticks_msec() / 1000.0})


func _head_angles() -> Vector2:
	if camera == null:
		return Vector2.ZERO
	var f := -camera.global_transform.basis.z
	return Vector2(wrapf(atan2(-f.x, -f.z) - state.get("op_rest_yaw", 0.0), -PI, PI), asin(clampf(f.y, -1, 1)))


func _process(delta: float) -> void:
	if not state.is_empty():
		position = state.op_rest_pos
		basis = Basis(Vector3.UP, state.op_rest_yaw)
		_placed = true
	elif not _placed and camera:
		position = camera.global_position
	if _pulses_left > 0:
		_pulse_wait -= delta
		if _pulse_wait <= 0.0:
			if input:
				input.pulse("right", 0.7, 0.06)
			_pulses_left -= 1
			_pulse_wait = 0.18
	_refresh += delta
	if _refresh >= 0.1:
		_refresh = 0.0
		_update()


func _update() -> void:
	var rtt := link.rtt_ms if link and link.connected else -1.0
	for c in _pills.get_children():
		c.queue_free()
	for p in HudModel.pills(state if rtt >= 0 else {}, rtt):
		var box := PanelContainer.new()
		var border := Color(UI.TONE[p.tone], 0.55) if p.tone in ["live", "arms", "rec"] else UI.EDGE
		box.add_theme_stylebox_override("panel", UI.glass(30, border))
		var row := HBoxContainer.new()
		row.add_child(UI.label("●", 22, UI.TONE[p.tone]))
		row.add_child(UI.label(p.text, 28, UI.TEXT))
		box.add_child(row)
		_pills.add_child(box)
	var now := Time.get_ticks_msec() / 1000.0
	notes = notes.filter(func(n): return now - n.t < NOTE_S).slice(0, 3)
	for c in _notes_box.get_children():
		c.queue_free()
	for n in notes:
		var warn := WARN_WORDS.any(func(w): return w in n.text)
		var card := UI.card()
		card[1].add_child(UI.para("●  " + n.text, 420, 24, UI.AMBER if warn else UI.CYAN))
		_notes_box.add_child(card[0])
	var mode: int = state.get("mode", 0)
	if not state.is_empty():
		var j: PackedFloat32Array = state.joints
		var head := _head_angles()
		_neck.dot = HudModel.neck_dot(j[16], j[17])
		_neck.ring = HudModel.neck_dot(head.x, head.y)
		_neck.queue_redraw()
		_neck_text.text = "pan %+d°   tilt %+d°" % [int(rad_to_deg(j[16])), int(rad_to_deg(j[17]))]
		_drive_caps.text = ("Drive · " + HudModel.gear_text(_gear) + " · R squeeze = gear").to_upper() if _gear > 0 \
			else "DRIVE"
		_drive_v.text = "%.2f m/s" % state.drive_v
		_drive_sub.text = "turn %d°/s · cap %.2f m/s" % [int(rad_to_deg(state.drive_w)), state.drive_cap]
		if input:
			_drive_sub.text += "\n" + HudModel.stick_text(input.last_l_stick, input.last_r_stick)
		twin.set_joints(j)
	_arms_title.text = HudModel.ARMS_TEXT.get(mode, "")
	_arms_body.text = "Zero servo power. Press X: match the rings, then the arms follow your hands." if mode == 0 \
		else "Hold trigger = grip. X folds the arms. Left stick press = emergency hold."
	_strip.bars = HudModel.lidar_bars(lidar)
	_strip.queue_redraw()
	_closest.text = HudModel.closest(lidar).text if lidar.size() == 360 else ""
	if mode in [1, 2, 3, 4]:
		_hint_l.text = "[X] Arms off: fold and go limp"
		_hint_r.text = "Hold trigger = grip, both hands"
	else:
		_hint_l.text = "[X] Arms on/off    [Y] Menu    L stick ←→ Turn"
		_hint_r.text = "R stick ↑↓ Drive    R squeeze Gear    [A] Neck on/off    [B] Record"
