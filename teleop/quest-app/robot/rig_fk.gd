## Forward kinematics over teleop/quest-app/assets/robot/rig.json (the same rig teleopd uses).
## Transforms are in ROS axes (x forward, y left, z up); ros_to_godot converts.
class_name RigFK
extends RefCounted

var data: Dictionary
var joints: Array = []
var by_child := {}


static func load_default() -> RigFK:
	return RigFK.new(JSON.parse_string(FileAccess.get_file_as_string("res://assets/robot/rig.json")))


static func rpy_basis(rpy: Array) -> Basis:
	return Basis(Vector3(0, 0, 1), rpy[2]) * Basis(Vector3(0, 1, 0), rpy[1]) * Basis(Vector3(1, 0, 0), rpy[0])


static func ros_to_godot(v: Vector3) -> Vector3:
	return Vector3(-v.y, v.z, -v.x)


## The same rotation expressed in Godot axes: G = M * B * M^T, column by column.
static func ros_basis_to_godot(b: Basis) -> Basis:
	return Basis(ros_to_godot(b * Vector3(0, -1, 0)), ros_to_godot(b * Vector3(0, 0, 1)),
		ros_to_godot(b * Vector3(-1, 0, 0)))


## A Godot camera basis (looks along -Z, +Y up) from a ROS frame whose x is forward and z is up.
static func camera_basis(ros_frame: Basis) -> Basis:
	var fwd := ros_to_godot(ros_frame.x)
	var up := ros_to_godot(ros_frame.z)
	var right := -ros_to_godot(ros_frame.y)
	return Basis(right, up, -fwd)


func _init(d: Dictionary) -> void:
	data = d
	for j in d.joints:
		var o := Transform3D(rpy_basis(j.rpy), Vector3(j.xyz[0], j.xyz[1], j.xyz[2]))
		var ax := Vector3(j.axis[0], j.axis[1], j.axis[2])
		var e := {"name": j.name, "type": j.type, "parent": j.parent, "child": j.child, "origin": o,
			"axis": ax.normalized() if ax.length() > 0 else ax, "mimic": j.mimic}
		joints.append(e)
		by_child[j.child] = e


func path_to(link: String) -> Array:
	var out := []
	while link != "base_link":
		var j = by_child[link]
		out.push_front(j)
		link = j.parent
	return out


func joint_motion(j: Dictionary, q: float) -> Transform3D:
	if j.type == "revolute" or j.type == "continuous":
		return Transform3D(Basis(j.axis, q), Vector3.ZERO)
	if j.type == "prismatic":
		return Transform3D(Basis.IDENTITY, j.axis * q)
	return Transform3D.IDENTITY


func joint_value(j: Dictionary, values: Dictionary) -> float:
	if j.mimic != null:
		return j.mimic.multiplier * values.get(j.mimic.joint, 0.0) + j.mimic.offset
	return values.get(j.name, 0.0)


func link_transform(link: String, values: Dictionary) -> Transform3D:
	var t := Transform3D.IDENTITY
	for j in path_to(link):
		t = t * j.origin * joint_motion(j, joint_value(j, values))
	return t


## Joint values from a state packet's 18 joints (L j1..j7, L grip 0-1, R j1..j7, R grip 0-1, pan, tilt).
static func values_from_state(joints: PackedFloat32Array, grip_open := 1.7, grip_closed := 0.6) -> Dictionary:
	var v := {}
	for side in ["L", "R"]:
		var o := 0 if side == "L" else 8
		for i in 7:
			v["%s_j%d" % [side, i + 1]] = joints[o + i]
		v["%s_gripper" % side] = grip_open + joints[o + 7] * (grip_closed - grip_open)
	v["neck_pan"] = joints[16]
	v["neck_tilt"] = joints[17]
	return v


## Gripper tip (the TCP the IK drives) in ROS base_link coordinates.
func tcp_position(side: String, values: Dictionary) -> Vector3:
	var tcp: Dictionary = data.tcp[side]
	return link_transform(tcp.link, values) * Vector3(tcp.xyz[0], tcp.xyz[1], tcp.xyz[2])
