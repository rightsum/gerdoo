## Entry scene: starts OpenXR and wires the app together.
extends Node3D

@onready var status: Label3D = $Status


func _ready() -> void:
	var xr := XRServer.find_interface("OpenXR")
	if xr and xr.is_initialized():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		get_viewport().use_xr = true
	else:
		status.text = "Gerdoo Teleop · OpenXR not available"
