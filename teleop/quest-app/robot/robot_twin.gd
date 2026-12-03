## Gerdoo built from rig.json: one node per link, joints driven from a state packet's 18 joint values.
## Children of the internal "ros" node are in ROS axes; the node itself converts to Godot axes.
class_name RobotTwin
extends Node3D

const ROS_TO_GODOT := Basis(Vector3(0, 0, -1), Vector3(-1, 0, 0), Vector3(0, 1, 0))

var fk: RigFK
var ros := Node3D.new()
var _motion := {}
var _links := {}
var _tcp := {}


func build(rig: RigFK, with_meshes := true) -> void:
	fk = rig
	ros.basis = ROS_TO_GODOT
	add_child(ros)
	_links["base_link"] = ros
	for j in fk.joints:
		var at := Node3D.new()
		at.name = "%s_origin" % j.name
		at.transform = j.origin
		_links[j.parent].add_child(at)
		var link := Node3D.new()
		link.name = j.child
		at.add_child(link)
		_links[j.child] = link
		if j.type != "fixed":
			_motion[j.name] = link
	if with_meshes:
		for link_name in fk.data.links:
			for v in fk.data.links[link_name].visuals:
				_add_visual(_links[link_name], v)
	for side in ["L", "R"]:
		var tcp: Dictionary = fk.data.tcp[side]
		var m := Node3D.new()
		m.name = "%s_tcp" % side
		m.position = Vector3(tcp.xyz[0], tcp.xyz[1], tcp.xyz[2])
		_links[tcp.link].add_child(m)
		_tcp[side] = m


func _add_visual(link: Node3D, v: Dictionary) -> void:
	var scene: PackedScene = load("res://assets/robot/" + v.mesh)
	if scene == null:
		return
	var inst := scene.instantiate()
	inst.transform = Transform3D(RigFK.rpy_basis(v.rpy), Vector3(v.xyz[0], v.xyz[1], v.xyz[2]))
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(v.color[0], v.color[1], v.color[2])
	mat.roughness = 0.7
	for n in inst.find_children("*", "MeshInstance3D", true, false):
		(n as MeshInstance3D).material_override = mat
	link.add_child(inst)


func set_joints(q: PackedFloat32Array) -> void:
	var values := RigFK.values_from_state(q)
	for j in fk.joints:
		if _motion.has(j.name):
			_motion[j.name].transform = fk.joint_motion(j, fk.joint_value(j, values))


func tcp_marker(side: String) -> Node3D:
	return _tcp[side]


## This node's descendant's transform relative to this node (works outside the scene tree, for tests).
func compose_to_root(n: Node3D) -> Transform3D:
	var t := Transform3D.IDENTITY
	while n != self:
		t = n.transform * t
		n = n.get_parent()
	return t
