## Entry scene: starts OpenXR and wires the app together.
extends Node3D

const S_SIM := 4

@onready var status: Label3D = $Status
@onready var link: RobotLink = $Link
@onready var video: VideoReceiver = $Video
@onready var sim: SimCameras = $Sim
@onready var head_patch: HeadPatch = $HeadPatch

var wrist_textures := {}
var _shot_path := ""
var _shot_at := 3.0


func _ready() -> void:
	var xr := XRServer.find_interface("OpenXR")
	if xr and xr.is_initialized():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		get_viewport().use_xr = true
	else:
		status.text = "Gerdoo Teleop · OpenXR not available"
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--screenshot="):
			_shot_path = a.trim_prefix("--screenshot=")
		elif a.begins_with("--after="):
			_shot_at = float(a.trim_prefix("--after="))
	link.state_received.connect(_on_state)
	video.frame_ready.connect(_on_frame)
	sim.frame_ready.connect(_on_frame)


func _on_state(s: Dictionary) -> void:
	head_patch.rest_yaw = s.op_rest_yaw
	if s.flags & S_SIM and not video.receiving:
		sim.set_state(s)
	else:
		sim.active = false


func _on_frame(cam: int, tex: Texture2D, meta: Dictionary) -> void:
	if cam == 0:
		head_patch.set_frame(tex, meta)
	else:
		wrist_textures[cam] = tex


func _process(_delta: float) -> void:
	if not link.is_paired():
		status.text = "Gerdoo Teleop · not paired (push pair.cfg with adb)"
	elif not link.connected:
		status.text = "Gerdoo Teleop · looking for the robot"
	else:
		status.text = "Gerdoo Teleop · connected · %d ms" % int(link.rtt_ms)
	status.visible = not link.connected
	if _shot_path != "" and Time.get_ticks_msec() / 1000.0 > _shot_at:
		get_viewport().get_texture().get_image().save_png(_shot_path)  # desktop preview, see teleop/README.md
		get_tree().quit()
