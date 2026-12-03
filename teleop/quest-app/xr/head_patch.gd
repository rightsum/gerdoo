## The head-camera picture, pinned in the world where the neck pointed when the frame was taken.
## It is re-placed every headset frame from the current head position, so head turns are drawn at
## headset rate and the picture settles as the neck catches up (spec 6.2).
class_name HeadPatch
extends Node3D

@export var camera: XRCamera3D
@export var hfov_deg := 62.0
@export var aspect := 16.0 / 9.0
@export var radius := 2.0

var scale_factor := 1.0
var elevation_offset_deg := 0.0
var rest_yaw := 0.0
var pan := 0.0
var tilt := 0.0
var quad: MeshInstance3D
var mat: ShaderMaterial


static func patch_basis(p: float, t: float, yaw: float) -> Basis:
	return Basis(Vector3.UP, yaw + p) * Basis(Vector3.RIGHT, t)


func _ready() -> void:
	var w := 2.0 * radius * tan(deg_to_rad(hfov_deg) / 2.0)
	var mesh := QuadMesh.new()
	mesh.size = Vector2(w, w / aspect)
	mat = ShaderMaterial.new()
	mat.shader = preload("res://xr/head_patch.gdshader")
	quad = MeshInstance3D.new()
	quad.mesh = mesh
	quad.material_override = mat
	quad.position = Vector3(0, 0, -radius)
	add_child(quad)
	visible = false


func set_frame(tex: Texture2D, meta: Dictionary) -> void:
	mat.set_shader_parameter("tex", tex)
	pan = meta.get("pan", 0.0)
	tilt = meta.get("tilt", 0.0)
	visible = true


func _process(_delta: float) -> void:
	if camera:
		global_position = camera.global_position
	basis = patch_basis(pan, tilt + deg_to_rad(elevation_offset_deg), rest_yaw)
	quad.scale = Vector3.ONE * scale_factor
