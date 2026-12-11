## Reads the headset and both controllers every physics frame (90 Hz) and sends one control packet.
class_name InputReader
extends Node

@export var camera: XRCamera3D
@export var left: XRController3D
@export var right: XRController3D
@export var link: RobotLink

signal pressed(button: String)

const NAMES := ["x", "y", "a", "b", "l_click", "r_click", "l_trig", "r_trig", "fold", "save", "discard", "gear1",
	"gear2", "gear3"]   # fold..gear3: not physical, the menu presses them (inject)
const RECENTER_HOLD_S := 0.3

var focused := false
var visible := false
var desktop := {}  # set by DesktopDriver when OpenXR is not running
var _inject := 0
var _inject_frames := 0
var _recentered_at := -100.0
var _prev_bits := 0
var pointing := false   # set by Pointer while the right controller is on a menu panel
var last_l_stick := Vector2.ZERO   # what was read from the controllers, for the drive card
var last_r_stick := Vector2.ZERO


static func pack_buttons(b: Dictionary) -> int:
	var bits := 0
	for i in NAMES.size():
		if b.get(NAMES[i], false):
			bits |= 1 << i
	return bits


## Press a button from the UI (e.g. the menu's "Fold now" = X): held for 3 packets so teleopd sees the edge.
func inject(name: String) -> void:
	_inject |= 1 << NAMES.find(name)
	_inject_frames = 3


static func edges(prev_bits: int, bits: int) -> Array:
	var out := []
	for i in NAMES.size():
		if bits & (1 << i) and not prev_bits & (1 << i):
			out.append(NAMES[i])
	return out


## A controller counts as tracked only while optically tracked: IMU-only poses drift, then snap back.
static func hand_tracked(has_data: bool, confidence: int) -> bool:
	return has_data and confidence == XRPose.XR_TRACKING_CONFIDENCE_HIGH


## pointing: the right controller points at a menu panel, so its trigger clicks there and not the right gripper.
static func flags(is_focused: bool, head: bool, l: bool, r: bool, pointing := false) -> int:
	return (1 if is_focused else 0) | (2 if head else 0) | (4 if l else 0) | (8 if r else 0) | (16 if pointing else 0)


static func pose_ok(p: Vector3, q: Quaternion) -> bool:
	return p.is_finite() and is_finite(q.x) and is_finite(q.y) and is_finite(q.z) and is_finite(q.w)


func _ready() -> void:
	var xr := XRServer.find_interface("OpenXR")
	if xr:
		xr.session_focussed.connect(func(): focused = true; visible = true)
		xr.session_visible.connect(func(): focused = false; visible = true)
		xr.session_stopping.connect(func(): focused = false; visible = false)
		# A system recentre (long-press Meta) shifts every pose: report nothing as tracked for a moment (teleopd
		# holds the arms and the neck), then recentre teleopd's operator frame.
		xr.pose_recentered.connect(func():
			_recentered_at = Time.get_ticks_msec() / 1000.0
			inject("r_click"))


func _hand(c: XRController3D) -> Array:
	var t := c.transform
	var q := t.basis.get_rotation_quaternion()
	var pose := c.get_pose()
	var conf := pose.tracking_confidence if pose else XRPose.XR_TRACKING_CONFIDENCE_NONE
	var ok := hand_tracked(c.get_has_tracking_data(), conf) and pose_ok(t.origin, q) and not _recentering()
	return [t.origin if ok else Vector3.ZERO, q if ok else Quaternion.IDENTITY, ok]


func _recentering() -> bool:
	return Time.get_ticks_msec() / 1000.0 - _recentered_at < RECENTER_HOLD_S


func control_fields() -> Dictionary:
	var head_q := camera.transform.basis.get_rotation_quaternion()
	var head_ok := pose_ok(camera.transform.origin, head_q) and not _recentering()
	var l := _hand(left)
	var r := _hand(right)
	var buttons := pack_buttons({
		"x": left.is_button_pressed("ax_button"), "y": left.is_button_pressed("by_button"),
		"a": right.is_button_pressed("ax_button"), "b": right.is_button_pressed("by_button"),
		"l_click": left.is_button_pressed("primary_click"), "r_click": right.is_button_pressed("primary_click"),
		"l_trig": left.get_float("trigger") > 0.5, "r_trig": right.get_float("trigger") > 0.5,
	})
	return {
		"flags": flags(focused, head_ok, l[2], r[2], pointing), "buttons": buttons,
		"head_pos": camera.transform.origin if head_ok else Vector3.ZERO,
		"head_quat": head_q if head_ok else Quaternion.IDENTITY,
		"left_pos": l[0], "left_quat": l[1], "right_pos": r[0], "right_quat": r[1],
		"l_squeeze": left.get_float("grip"), "r_squeeze": right.get_float("grip"),
		"l_trigger": left.get_float("trigger"), "r_trigger": right.get_float("trigger"),
		"l_stick": left.get_vector2("primary"), "r_stick": right.get_vector2("primary"),
	}


## Desktop preview overrides never apply on the headset.
static func desktop_allowed(is_android: bool) -> bool:
	return not is_android


func _physics_process(_delta: float) -> void:
	if link and camera and left and right:
		var f := control_fields()
		last_l_stick = f.l_stick
		last_r_stick = f.r_stick
		if not desktop.is_empty() and desktop_allowed(OS.has_feature("android")):
			f.buttons |= desktop.get("buttons", 0)
			for k in desktop:
				if k not in ["buttons", "focused"]:
					f[k] = desktop[k]
			f.flags = flags(desktop.get("focused", false), true, true, true)
		if _inject_frames > 0:
			f.buttons |= _inject
			_inject_frames -= 1
			if _inject_frames == 0:
				_inject = 0
		for name in edges(_prev_bits, f.buttons):
			pressed.emit(name)
		_prev_bits = f.buttons
		link.send_control(f)


## Haptics: side is "left" or "right"; amplitude 0..1.
func pulse(side: String, amplitude: float, duration_s: float) -> void:
	var c := left if side == "left" else right
	if c:
		c.trigger_haptic_pulse("haptic", 0.0, amplitude, duration_s, 0.0)
