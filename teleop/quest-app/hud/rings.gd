## Start-pose rings: where the robot's grippers are, placed relative to the operator's head the way the grippers
## sit relative to the robot's head camera. Cyan when that hand matches, amber with a hint otherwise.
class_name Rings
extends Node3D

const S_LEFT_AVAIL := 1
const S_RIGHT_AVAIL := 2

@export var link: RobotLink
@export var left: XRController3D
@export var right: XRController3D

var _rings := {}
var _labels := {}


static func ring_world(ring_pos_ros: Vector3, rest_pos: Vector3, rest_yaw: float) -> Vector3:
	return rest_pos + Basis(Vector3.UP, rest_yaw) * RigFK.ros_to_godot(ring_pos_ros)


static func offset_words(ctrl: Vector3, ring: Vector3, rest_yaw: float) -> String:
	var d := Basis(Vector3.UP, -rest_yaw) * (ctrl - ring)  # operator frame: x right, y up, z back
	var a := d.abs()
	if a.y >= a.x and a.y >= a.z:
		return "%d cm too %s" % [int(round(a.y * 100)), "high" if d.y > 0 else "low"]
	if a.x >= a.z:
		return "%d cm too far %s" % [int(round(a.x * 100)), "right" if d.x > 0 else "left"]
	return "%d cm %s" % [int(round(a.z * 100)), "too far forward" if d.z < 0 else "too close"]


static func step_states(mode: int, progress: float) -> Array:
	match mode:
		1:
			return ["now", "later", "later", "later"]
		2:
			return ["done", "done", "now", "later"] if progress > 0.0 else ["done", "now", "later", "later"]
		3:
			return ["done", "done", "done", "now"]
	return ["later", "later", "later", "later"]


func _ready() -> void:
	for side in ["L", "R"]:
		var m := MeshInstance3D.new()
		var t := TorusMesh.new()
		t.inner_radius = 0.05
		t.outer_radius = 0.062
		m.mesh = t
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		m.material_override = mat
		add_child(m)
		_rings[side] = m
		var l := Label3D.new()
		l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		l.pixel_size = 0.0005
		l.font_size = 32
		l.outline_size = 8
		add_child(l)
		_labels[side] = l
	visible = false


func _process(_delta: float) -> void:
	var s: Dictionary = link.last_state if link else {}
	visible = not s.is_empty() and int(s.mode) in [1, 2, 3]
	if not visible:
		return
	for side in ["L", "R"]:
		var avail: bool = s.flags & (S_LEFT_AVAIL if side == "L" else S_RIGHT_AVAIL)
		_rings[side].visible = avail
		_labels[side].visible = avail
		if not avail:
			continue
		var r: Array = s.ring_L if side == "L" else s.ring_R
		var world := ring_world(Vector3(r[0], r[1], r[2]), s.op_rest_pos, s.op_rest_yaw)
		var approach := Basis(Quaternion(r[3], r[4], r[5], r[6])) * Vector3(1, 0, 0)
		var dir := Basis(Vector3.UP, s.op_rest_yaw) * RigFK.ros_to_godot(approach)
		_rings[side].global_transform = Transform3D(Basis(Quaternion(Vector3.UP, dir.normalized())), world)
		var matched: bool = s.match_bits & (1 if side == "L" else 2)
		var color := UI.CYAN if matched else UI.AMBER
		_rings[side].material_override.albedo_color = color
		var name := "Left hand" if side == "L" else "Right hand"
		var ctrl: XRController3D = left if side == "L" else right
		_labels[side].text = name + (" matched" if matched else ": " + offset_words(ctrl.global_position, world,
			s.op_rest_yaw)) if ctrl else name
		_labels[side].modulate = color
		_labels[side].global_position = world + Vector3(0, 0.1, 0)
