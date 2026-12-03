## Entry scene: starts OpenXR and wires the app together.
extends Node3D

const S_SIM := 4

@onready var status: Label3D = $Status
@onready var link: RobotLink = $Link
@onready var video: VideoReceiver = $Video
@onready var sim: SimCameras = $Sim
@onready var head_patch: HeadPatch = $HeadPatch
@onready var hud: Hud = $Hud
@onready var cam: XRCamera3D = $XROrigin3D/XRCamera3D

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
		cam.fov = 100.0  # desktop preview: see more of the HUD
	var env := WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color("#05070B")
	add_child(env)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-40, 25, 0)
	add_child(sun)
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--look="):  # desktop preview: turn the whole view
			$XROrigin3D.rotation_degrees.y = float(a.trim_prefix("--look="))
		if a.begins_with("--screenshot="):
			_shot_path = a.trim_prefix("--screenshot=")
		elif a.begins_with("--after="):
			_shot_at = float(a.trim_prefix("--after="))
	if not link.is_paired():   # no pair.cfg: pair with the code on the robot's touchscreen
		$Pairing.paired.connect(func(): link.load_pair_cfg())
		$Pairing.start()
	link.state_received.connect(_on_state)
	$Input.pressed.connect(_on_pressed)
	video.frame_ready.connect(_on_frame)
	sim.frame_ready.connect(_on_frame)


func _on_state(s: Dictionary) -> void:
	head_patch.rest_yaw = s.op_rest_yaw
	if s.flags & S_SIM and not video.receiving:
		sim.set_state(s)
	else:
		sim.active = false


func _on_pressed(_button: String) -> void:
	pass  # B (record) is decided by teleopd; its notes come back in the state


func _on_frame(cam: int, tex: Texture2D, meta: Dictionary) -> void:
	if cam == 0:
		head_patch.set_frame(tex, meta)
	else:
		wrist_textures[cam] = tex
		$Hud/Arms.set_wrist(cam, tex)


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
