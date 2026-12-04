## Desktop preview only (no OpenXR): scripted input so the HUD flows can be checked on a Mac without the headset.
##   -- --press=a@1.0,x@2.0     press a button at a time (s)      --auto-rings   hands follow the rings
##   -- --stick=ry:1.0@4-9      hold a stick axis (lx, ly, rx, ry) between two times
##   -- --squeeze=r:1.0@12      set a squeeze value from a time
class_name DesktopDriver
extends Node

@export var input: InputReader
@export var link: RobotLink

var presses := []
var sticks := []
var squeezes := []
var auto_rings := false
var hands_off := 0.0   # --hands-off=m: the hands sit this far from the rings (preview of the hand markers)
var _t := 0.0


## Only the Mac preview. On the Quest OpenXR may not be initialised yet when this runs, so Android alone rules it
## out (it once stayed alive on the headset and zeroed the joysticks).
static func should_run(is_android: bool, xr_initialized: bool) -> bool:
	return not is_android and not xr_initialized


func _ready() -> void:
	var xr := XRServer.find_interface("OpenXR")
	if not should_run(OS.has_feature("android"), xr != null and xr.is_initialized()):
		queue_free()
		return
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--press="):
			for p in a.trim_prefix("--press=").split(","):
				var kv := p.split("@")
				presses.append({"name": kv[0], "t": float(kv[1])})
		elif a.begins_with("--stick="):
			for p in a.trim_prefix("--stick=").split(","):
				var kv := p.split("@")
				var axis := kv[0].split(":")
				var span := kv[1].split("-")
				sticks.append({"axis": axis[0], "v": float(axis[1]), "t0": float(span[0]), "t1": float(span[1])})
		elif a.begins_with("--squeeze="):
			for p in a.trim_prefix("--squeeze=").split(","):
				var kv := p.split("@")
				var sv := kv[0].split(":")
				squeezes.append({"side": sv[0], "v": float(sv[1]), "t": float(kv[1])})
		elif a == "--auto-rings":
			auto_rings = true
		elif a.begins_with("--hands-off="):
			auto_rings = true
			hands_off = float(a.trim_prefix("--hands-off="))


func _physics_process(delta: float) -> void:
	_t += delta
	var o := {"focused": true, "buttons": 0}
	for p in presses:
		if _t >= p.t and _t < p.t + 0.1:
			o.buttons |= 1 << InputReader.NAMES.find(p.name)
	var ls := Vector2.ZERO
	var rs := Vector2.ZERO
	for s in sticks:
		if _t >= s.t0 and _t < s.t1:
			match s.axis:
				"lx": ls.x = s.v
				"ly": ls.y = s.v
				"rx": rs.x = s.v
				"ry": rs.y = s.v
	o.l_stick = ls
	o.r_stick = rs
	for s in squeezes:
		if _t >= s.t:
			o["l_squeeze" if s.side == "l" else "r_squeeze"] = s.v
	var st: Dictionary = link.last_state
	if auto_rings and not st.is_empty():
		for side in ["L", "R"]:
			var r: Array = st.ring_L if side == "L" else st.ring_R
			var world := Rings.ring_world(Vector3(r[0], r[1], r[2]), st.op_rest_pos, st.op_rest_yaw)
			var ros_b := Basis(Quaternion(r[3], r[4], r[5], r[6]))
			var g := Basis(Vector3.UP, st.op_rest_yaw) * RigFK.ros_basis_to_godot(ros_b)
			# the gripper frame in Godot axes: its approach (ROS +x) is -Z and its up (ROS +z) is +Y, like a controller's aim
			var aim := g
			var key := "left" if side == "L" else "right"
			if hands_off > 0.0:   # off the ring, twisted 30 degrees, drawn as if tracked
				world += Vector3(hands_off if side == "R" else -hands_off, -hands_off * 0.6, hands_off * 0.4)
				aim = aim * Basis(Vector3.UP, deg_to_rad(30))
				var ctrl: XRController3D = input.left if side == "L" else input.right
				ctrl.global_transform = Transform3D(aim, world)
				ctrl.set_meta("desktop_pose", true)
			o[key + "_pos"] = world
			o[key + "_quat"] = aim.get_rotation_quaternion()
	input.desktop = o
