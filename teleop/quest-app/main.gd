## Entry scene: starts OpenXR and wires the app together.
extends Node3D

@onready var status: Label3D = $Status
@onready var link: RobotLink = $Link


func _ready() -> void:
	var xr := XRServer.find_interface("OpenXR")
	if xr and xr.is_initialized():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		get_viewport().use_xr = true
	else:
		status.text = "Gerdoo Teleop · OpenXR not available"


func _process(_delta: float) -> void:
	if not link.is_paired():
		status.text = "Gerdoo Teleop · not paired (push pair.cfg with adb)"
	elif not link.connected:
		status.text = "Gerdoo Teleop · looking for the robot"
	else:
		status.text = "Gerdoo Teleop · connected · %d ms" % int(link.rtt_ms)
