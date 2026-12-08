## In sim mode the app renders the robot's cameras itself: the web demo's room (and, from Task 13, the full-size
## robot) in a separate World3D, seen from the head camera and both wrist cameras at the measured joint angles.
## Emits the same frame_ready signal as VideoReceiver; meta carries the neck angles the frame was rendered at.
class_name SimCameras
extends Node

signal frame_ready(cam: int, tex: Texture2D, meta: Dictionary)

const HEAD_HZ := 25.0
const WRIST_HZ := 15.0

var fk: RigFK
var world := World3D.new()
var room: SimRoom
var robot_root := Node3D.new()
var twin := RobotTwin.new()
var state := {}
var active := false
var _vps: Array[SubViewport] = []
var _cams: Array[Camera3D] = []
var _t := [0.0, 0.0, 0.0]


func _ready() -> void:
	fk = RigFK.load_default()
	var sizes := [Vector2i(960, 540), Vector2i(320, 200), Vector2i(320, 200)]
	var fovs := [62.0, 75.0, 75.0]
	for i in 3:
		var vp := SubViewport.new()
		vp.size = sizes[i]
		vp.world_3d = world
		vp.render_target_update_mode = SubViewport.UPDATE_DISABLED
		var cam := Camera3D.new()
		cam.keep_aspect = Camera3D.KEEP_WIDTH
		cam.fov = fovs[i]
		cam.near = 0.02
		vp.add_child(cam)
		add_child(vp)
		_vps.append(vp)
		_cams.append(cam)
	room = SimRoom.new()
	room.build(SimRoom.load_room("res://assets/sim_room.json"))
	_vps[0].add_child(room)
	_vps[0].add_child(robot_root)
	twin.build(fk)
	robot_root.add_child(twin)


func set_state(s: Dictionary) -> void:
	state = s
	active = true


func _base() -> Transform3D:
	return Transform3D(Basis(Vector3(0, 0, 1), state.base_yaw), Vector3(state.base_x, state.base_y, 0.0))


func _place(i: int, ros: Transform3D) -> void:
	_cams[i].transform = Transform3D(RigFK.camera_basis(ros.basis), RigFK.ros_to_godot(ros.origin))


func _process(delta: float) -> void:
	if not active or state.is_empty():
		return
	var values := RigFK.values_from_state(state.joints)
	var base := _base()
	robot_root.transform = Transform3D(RigFK.ros_basis_to_godot(base.basis), RigFK.ros_to_godot(base.origin))
	twin.set_joints(state.joints)
	for i in 3:
		_t[i] += delta
	if _t[0] >= 1.0 / HEAD_HZ:
		_t[0] = 0.0
		var cam_cfg: Dictionary = fk.data.head_camera
		var t := base * fk.link_transform(cam_cfg.link, values)
		t = t * Transform3D(Basis.IDENTITY, Vector3(cam_cfg.xyz[0], cam_cfg.xyz[1], cam_cfg.xyz[2]))
		_place(0, t)
		_vps[0].render_target_update_mode = SubViewport.UPDATE_ONCE
		frame_ready.emit(0, _vps[0].get_texture(), {"pan": values.neck_pan, "tilt": values.neck_tilt})
	for side in [1, 2]:
		if _t[side] < 1.0 / WRIST_HZ:
			continue
		_t[side] = 0.0
		var s := "L" if side == 1 else "R"
		var wc: Dictionary = fk.data.wrist_camera[s]
		var g := base * fk.link_transform(wc.link, values)
		var fwd := Vector3(wc.forward[0], wc.forward[1], wc.forward[2])
		var up := Vector3(wc.up[0], wc.up[1], wc.up[2])
		var local := Transform3D(Basis(fwd, up.cross(fwd), up), Vector3(wc.xyz[0], wc.xyz[1], wc.xyz[2]))
		_place(side, g * local)
		_vps[side].render_target_update_mode = SubViewport.UPDATE_ONCE
		frame_ready.emit(side, _vps[side].get_texture(), {"pan": 0.0, "tilt": 0.0})
