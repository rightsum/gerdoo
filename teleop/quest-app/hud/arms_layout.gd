## Arms-mode layout (mockup board 3): the head view shrinks and lifts, both wrist cameras show side by side with
## grip meters, and the engage stepper shows above. A child of Hud, so it lives in the operator's rest frame.
class_name ArmsLayout
extends Node3D

const S_LEFT_AVAIL := 1
const S_RIGHT_AVAIL := 2
const STEPS := ["Arms unfold slowly to ready", "Match both rings", "Hold still 1 s", "Follow ramps up over 3 s"]

@export var link: RobotLink
@export var head_patch: HeadPatch

var _wrist := {}
var _stepper: HudPanel
var _step_labels: Array[Label] = []


func _ready() -> void:
	for cam in [1, 2]:
		var holder := Node3D.new()
		holder.transform = HudPanel.placement(16.0 if cam == 1 else -16.0, -13.0)
		add_child(holder)
		var quad := MeshInstance3D.new()
		var mesh := QuadMesh.new()
		mesh.size = Vector2(0.62, 0.39)
		quad.mesh = mesh
		var mat := ShaderMaterial.new()
		mat.shader = preload("res://xr/head_patch.gdshader")
		mat.set_shader_parameter("mono", 1.0)
		mat.set_shader_parameter("fade", 0.02)
		quad.material_override = mat
		holder.add_child(quad)
		var meter := HudPanel.new(0.62, 0.06)
		meter.transform = HudPanel.placement(16.0 if cam == 1 else -16.0, -19.6)
		add_child(meter)
		var row := meter.fill(HBoxContainer.new())
		row.add_theme_constant_override("separation", 14)
		var name := UI.label("LEFT WRIST" if cam == 1 else "RIGHT WRIST", 24, UI.LABEL, true)
		var bar := ProgressBar.new()
		bar.show_percentage = false
		bar.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		bar.custom_minimum_size = Vector2(0, 18)
		var fill := StyleBoxFlat.new()
		fill.bg_color = UI.AMBER
		fill.set_corner_radius_all(9)
		bar.add_theme_stylebox_override("fill", fill)
		var bg := StyleBoxFlat.new()
		bg.bg_color = Color(1, 1, 1, 0.12)
		bg.set_corner_radius_all(9)
		bar.add_theme_stylebox_override("background", bg)
		var pct := UI.label("0%", 26)
		row.add_child(name)
		row.add_child(bar)
		row.add_child(pct)
		_wrist[cam] = {"holder": holder, "mat": mat, "meter": meter, "bar": bar, "pct": pct, "frame_ms": -1000000}
	_stepper = HudPanel.new(1.3, 0.16)
	_stepper.transform = HudPanel.placement(0.0, 29.0)
	add_child(_stepper)
	var v := _stepper.fill(VBoxContainer.new())
	v.add_child(UI.label("Put your hands in the rings", 40, UI.TEXT, true))
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 18)
	for i in STEPS.size():
		var l := UI.label("%d  %s" % [i + 1, STEPS[i]], 22, UI.MUTED)
		row.add_child(l)
		_step_labels.append(l)
	v.add_child(row)


func set_wrist(cam: int, tex: Texture2D, now_ms: int = -1) -> void:
	if _wrist.has(cam):
		_wrist[cam].mat.set_shader_parameter("tex", tex)
		_wrist[cam].frame_ms = now_ms if now_ms >= 0 else Time.get_ticks_msec()


## The head patch's stale rule for the wrist views: dimmed when the newest frame is older than 0.3 s.
func update_dim(now_ms: int) -> void:
	for cam in _wrist:
		_wrist[cam].mat.set_shader_parameter("dim", HeadPatch.dim_for_age((now_ms - _wrist[cam].frame_ms) / 1000.0))


func wrist_dim(cam: int) -> float:
	return float(_wrist[cam].mat.get_shader_parameter("dim"))


func _process(_delta: float) -> void:
	update_dim(Time.get_ticks_msec())
	var s: Dictionary = link.last_state if link else {}
	var mode: int = s.get("mode", 0)
	var arms_on := mode in [1, 2, 3, 4, 6]
	if head_patch:
		head_patch.scale_factor = 0.72 if arms_on else 1.0
		head_patch.elevation_offset_deg = 7.0 if arms_on else 0.0
	for cam in [1, 2]:
		var avail: bool = not s.is_empty() and s.flags & (S_LEFT_AVAIL if cam == 1 else S_RIGHT_AVAIL)
		var w: Dictionary = _wrist[cam]
		w.holder.visible = arms_on and avail
		w.meter.visible = arms_on and avail
		if arms_on and avail:
			var g: float = s.joints[7 if cam == 1 else 15]
			w.bar.value = g * 100.0
			w.pct.text = "%d%%" % int(round(g * 100.0))
	_stepper.visible = mode in [1, 2, 3]
	if _stepper.visible:
		var states := Rings.step_states(mode, s.get("progress", 0.0))
		for i in _step_labels.size():
			_step_labels[i].add_theme_color_override("font_color",
				UI.CYAN if states[i] == "done" else (UI.AMBER if states[i] == "now" else UI.MUTED))
