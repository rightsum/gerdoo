extends RefCounted


func test_wrist_panel_dims_when_its_frames_stop() -> void:
	# Phase 3 review I5: an unplugged wrist camera must not leave a live-looking frozen frame.
	var layout := ArmsLayout.new()
	layout._ready()
	var img := Image.create(4, 4, false, Image.FORMAT_RGB8)
	layout.set_wrist(2, ImageTexture.create_from_image(img), 1000)
	layout.update_dim(1100)
	T.near(float(layout.wrist_dim(2)), 1.0, 1e-6, "fresh right wrist at full brightness")
	T.near(float(layout.wrist_dim(1)), 0.35, 1e-6, "left wrist never received a frame: dimmed")
	layout.update_dim(1500)
	T.near(float(layout.wrist_dim(2)), 0.35, 1e-6, "0.5 s without a frame: dimmed")
	layout.free()
