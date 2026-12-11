## Laser pointer from the right controller: hovers and clicks (trigger) the 2D UI of registered HudPanels.
class_name Pointer
extends Node3D

@export var right: XRController3D
@export var input: InputReader

var panels: Array[HudPanel] = []
var _laser := MeshInstance3D.new()
var _dot := MeshInstance3D.new()
var _hover: HudPanel
var _px := Vector2.ZERO


static func hit_uv(origin: Vector3, dir: Vector3, panel: Transform3D, size_m: Vector2) -> Vector2:
	var n := panel.basis.z.normalized()
	var denom := dir.dot(n)
	if absf(denom) < 1e-6:
		return Vector2(-1, -1)
	var t := (panel.origin - origin).dot(n) / denom
	if t < 0:
		return Vector2(-1, -1)
	var local := panel.affine_inverse() * (origin + dir * t)
	var uv := Vector2(local.x / size_m.x + 0.5, 0.5 - local.y / size_m.y)
	if uv.x < 0 or uv.x > 1 or uv.y < 0 or uv.y > 1:
		return Vector2(-1, -1)
	return uv


func _ready() -> void:
	var cyl := CylinderMesh.new()
	cyl.top_radius = 0.0015
	cyl.bottom_radius = 0.0015
	cyl.height = 1.0
	_laser.mesh = cyl
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = UI.CYAN
	_laser.material_override = mat
	add_child(_laser)
	var sph := SphereMesh.new()
	sph.radius = 0.008
	sph.height = 0.016
	_dot.mesh = sph
	_dot.material_override = mat
	add_child(_dot)
	if input:
		input.pressed.connect(_on_pressed)


func _process(_delta: float) -> void:
	_hover = null
	var any := panels.any(func(p): return p.is_visible_in_tree())
	_laser.visible = any and right != null
	_dot.visible = false
	if input:
		input.pointing = false
	if not any or right == null:
		return
	var o := right.global_position
	var d := -right.global_transform.basis.z
	var length := 3.0
	for p in panels:
		if not p.is_visible_in_tree():
			continue
		var uv := hit_uv(o, d, p.global_transform, p.size_m)
		if uv.x >= 0:
			_hover = p
			_px = uv * Vector2(p.viewport.size)
			var motion := InputEventMouseMotion.new()
			motion.position = _px
			p.viewport.push_input(motion)
			var hit := p.global_transform.origin + p.global_transform.basis * Vector3((uv.x - 0.5) * p.size_m.x,
				(0.5 - uv.y) * p.size_m.y, 0)
			length = o.distance_to(hit)
			_dot.global_position = hit
			_dot.visible = true
			if input:
				input.pointing = true
			break
	_laser.global_transform = Transform3D(Basis.looking_at(d) * Basis(Vector3.RIGHT, PI / 2), o + d * length / 2)
	_laser.scale = Vector3(1, length, 1)


func _on_pressed(button: String) -> void:
	if button != "r_trig" or _hover == null:
		return
	for down in [true, false]:
		var e := InputEventMouseButton.new()
		e.button_index = MOUSE_BUTTON_LEFT
		e.pressed = down
		e.position = _px
		_hover.viewport.push_input(e)
