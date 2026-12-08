## Start-pose rings: where the robot's grippers are, placed relative to the operator's head the way the grippers
## sit relative to the robot's head camera. Cyan when that hand matches, amber with a hint otherwise.
## Each hand is drawn (a dot with a pointer along the controller's pointing direction), with a line to its ring and
## "12 cm · 40°" beside it; the ring's own pointer shows which way to point. teleopd matches within 7 cm and 40°.
class_name Rings
extends Node3D

const S_LEFT_AVAIL := 1
const S_RIGHT_AVAIL := 2

@export var link: RobotLink
@export var left: XRController3D
@export var right: XRController3D

const MATCH_M := 0.07
const MATCH_DEG := 40.0

var _rings := {}
var _labels := {}
var _hands := {}
var _lines := {}


## Degrees between where the controller points (its -Z) and the ring's axis.
static func aim_error_deg(ctrl_basis: Basis, ring_dir: Vector3) -> float:
	return rad_to_deg((-ctrl_basis.z).normalized().angle_to(ring_dir.normalized()))


static func hint(dist_m: float, deg: float, close: bool) -> String:
	if close:
		return "OK: hold still"
	return "%d cm · %d°" % [int(round(dist_m * 100)), int(round(deg))]


static func _unshaded(color: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	m.albedo_color = color
	return m


static func _stick(length: float, radius: float) -> MeshInstance3D:
	var mi := MeshInstance3D.new()
	var c := CylinderMesh.new()
	c.height = length
	c.top_radius = radius
	c.bottom_radius = radius
	mi.mesh = c
	return mi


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
		var axis := _stick(0.12, 0.004)        # which way to point: along the ring's axis
		axis.position = Vector3(0, 0.06, 0)
		axis.material_override = mat
		m.add_child(axis)
		add_child(m)
		_rings[side] = m
		var hand := Node3D.new()                # where the hand is: a dot and a pointer along its aim
		var dot := MeshInstance3D.new()
		var sphere := SphereMesh.new()
		sphere.radius = 0.018
		sphere.height = 0.036
		dot.mesh = sphere
		hand.add_child(dot)
		var aim := _stick(0.1, 0.004)
		aim.transform = Transform3D(Basis(Vector3.RIGHT, -PI / 2), Vector3(0, 0, -0.05))
		hand.add_child(aim)
		hand.set_meta("mat", _unshaded(UI.AMBER))
		dot.material_override = hand.get_meta("mat")
		aim.material_override = hand.get_meta("mat")
		add_child(hand)
		_hands[side] = hand
		var line := MeshInstance3D.new()
		line.mesh = ImmediateMesh.new()
		line.material_override = _unshaded(UI.AMBER)
		line.top_level = true
		add_child(line)
		_lines[side] = line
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
		_hands[side].visible = false
		_lines[side].visible = false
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
		var text := name
		if ctrl and (ctrl.get_has_tracking_data() or ctrl.has_meta("desktop_pose")):
			var hand_pos := ctrl.global_position
			var dist := hand_pos.distance_to(world)
			var deg := aim_error_deg(ctrl.global_basis, dir)
			var close := matched or (dist <= MATCH_M and deg <= MATCH_DEG)
			var hcolor := UI.CYAN if close else UI.AMBER
			_hands[side].visible = true
			_hands[side].global_transform = ctrl.global_transform
			_hands[side].get_meta("mat").albedo_color = hcolor
			var im: ImmediateMesh = _lines[side].mesh
			im.clear_surfaces()
			im.surface_begin(Mesh.PRIMITIVE_LINES)
			im.surface_add_vertex(hand_pos)
			im.surface_add_vertex(world)
			im.surface_end()
			_lines[side].material_override.albedo_color = hcolor
			_lines[side].visible = not matched
			text = name + (": matched" if matched else ": " + hint(dist, deg, close) + "\n" +
				offset_words(hand_pos, world, s.op_rest_yaw))
		_labels[side].text = text
		_labels[side].modulate = color
		_labels[side].global_position = world + Vector3(0, 0.1, 0)
