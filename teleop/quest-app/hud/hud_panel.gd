## A flat panel in 3D showing a 2D UI: a SubViewport rendered onto a quad that faces the operator.
class_name HudPanel
extends Node3D

const PX_PER_M := 800.0

var viewport := SubViewport.new()
var root := Control.new()
var quad := MeshInstance3D.new()
var size_m: Vector2


func _init(width_m: float, height_m: float) -> void:
	size_m = Vector2(width_m, height_m)
	viewport.size = Vector2i(int(width_m * PX_PER_M), int(height_m * PX_PER_M))
	viewport.transparent_bg = true
	viewport.disable_3d = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	viewport.add_child(root)
	root.position = Vector2.ZERO
	root.size = Vector2(viewport.size)  # explicit sizes: anchors pick up the window's HiDPI scale on a Mac
	add_child(viewport)
	var mesh := QuadMesh.new()
	mesh.size = size_m
	quad.mesh = mesh
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mat.albedo_texture = viewport.get_texture()
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	quad.material_override = mat
	add_child(quad)


## Add a control that fills the panel.
func fill(c: Control) -> Control:
	root.add_child(c)
	c.position = Vector2.ZERO
	c.size = Vector2(viewport.size)
	return c


## Place on a sphere of `dist` metres around the parent's origin (the operator's head), facing it.
func place(yaw_deg: float, elev_deg: float, dist := 2.0) -> void:
	transform = placement(yaw_deg, elev_deg, dist)


static func placement(yaw_deg: float, elev_deg: float, dist := 2.0) -> Transform3D:
	var y := deg_to_rad(yaw_deg)
	var e := deg_to_rad(elev_deg)
	return Transform3D(Basis(Vector3.UP, y) * Basis(Vector3.RIGHT, e),
		Vector3(-sin(y) * cos(e), sin(e), -cos(y) * cos(e)) * dist)
