## The web demo's room (teleop/sim_room.json, ROS axes) built as Godot geometry.
class_name SimRoom
extends Node3D

const WALL := Color(0.24, 0.26, 0.3)
const THING := Color(0.32, 0.27, 0.22)
const FLOOR := Color(0.18, 0.16, 0.14)


static func load_room(path: String) -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(path))


static func _mat(c: Color) -> StandardMaterial3D:
	var m := StandardMaterial3D.new()
	m.albedo_color = c
	m.roughness = 0.9
	return m


func build(room: Dictionary) -> void:
	var floor := MeshInstance3D.new()
	var pm := PlaneMesh.new()
	pm.size = Vector2(14, 14)
	floor.mesh = pm
	floor.material_override = _mat(FLOOR)
	add_child(floor)
	for b in room.boxes:
		var m := MeshInstance3D.new()
		var bm := BoxMesh.new()
		bm.size = Vector3(b.size[1], b.size[2], b.size[0])  # ROS (x, y, z) extents -> Godot (z, x, y)
		m.mesh = bm
		m.position = RigFK.ros_to_godot(Vector3(b.center[0], b.center[1], b.center[2]))
		m.material_override = _mat(WALL if str(b.name).begins_with("wall") else THING)
		m.name = str(b.name)
		add_child(m)
	for c in room.cylinders:
		var m := MeshInstance3D.new()
		var cm := CylinderMesh.new()
		cm.top_radius = c.radius
		cm.bottom_radius = c.radius
		cm.height = c.height
		m.mesh = cm
		m.position = RigFK.ros_to_godot(Vector3(c.center[0], c.center[1], c.center[2]))
		m.material_override = _mat(THING)
		m.name = str(c.name)
		add_child(m)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-55, 30, 0)
	add_child(sun)
	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.36, 0.4, 0.46)
	env.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.environment.ambient_light_color = Color(0.7, 0.72, 0.78)
	env.environment.ambient_light_energy = 0.6
	add_child(env)
