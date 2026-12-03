extends RefCounted

var fixtures := ProjectSettings.globalize_path("res://") + "/../fixtures/"


func _cases() -> Array:
	return JSON.parse_string(FileAccess.get_file_as_string(fixtures + "fk.json"))


func _joints(side: String, q: Array) -> PackedFloat32Array:
	var j := PackedFloat32Array()
	j.resize(18)
	var o := 0 if side == "L" else 8
	for i in 7:
		j[o + i] = q[i]
	return j


func test_fk_matches_python() -> void:
	var fk := RigFK.load_default()
	for c in _cases():
		var p := fk.tcp_position(c.side, RigFK.values_from_state(_joints(c.side, c.q)))
		T.vec_near(p, Vector3(c.tcp[0], c.tcp[1], c.tcp[2]), 0.001, "%s tcp" % c.side)


func test_twin_nodes_match_fk() -> void:
	var twin := RobotTwin.new()
	twin.build(RigFK.load_default(), false)
	for c in _cases().slice(0, 4):
		twin.set_joints(_joints(c.side, c.q))
		var t := twin.compose_to_root(twin.tcp_marker(c.side))
		var want := RigFK.ros_to_godot(Vector3(c.tcp[0], c.tcp[1], c.tcp[2]))
		T.vec_near(t.origin, want, 0.001, "%s marker in Godot axes" % c.side)
	twin.free()
