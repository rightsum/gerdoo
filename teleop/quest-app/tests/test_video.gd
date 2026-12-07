extends RefCounted


func _frag(fid: int, idx: int, count: int, payload: PackedByteArray) -> Dictionary:
	return {"cam": 0, "frame_id": fid, "frag_idx": idx, "frag_count": count, "t_capture_us": 1000 * fid,
		"pan": 0.1, "tilt": -0.1, "payload": payload}


func test_assembler_completes_in_any_order() -> void:
	var a := FrameAssembler.new()
	T.ok(a.add(_frag(5, 2, 3, PackedByteArray([7, 8]))).is_empty(), "partial")
	T.ok(a.add(_frag(5, 0, 3, PackedByteArray([1, 2, 3]))).is_empty(), "partial")
	var done := a.add(_frag(5, 1, 3, PackedByteArray([4, 5, 6])))
	T.ok(done.jpeg == PackedByteArray([1, 2, 3, 4, 5, 6, 7, 8]), "joined in index order")
	T.eq(int(done.frame_id), 5, "frame id")
	T.near(done.pan, 0.1, 1e-6, "pan carried")


func test_assembler_newer_drops_older() -> void:
	var a := FrameAssembler.new()
	a.add(_frag(5, 0, 2, PackedByteArray([1])))
	a.add(_frag(6, 0, 2, PackedByteArray([9])))  # a newer frame starts: frame 5 is abandoned
	T.ok(a.add(_frag(5, 1, 2, PackedByteArray([2]))).is_empty(), "late piece of an abandoned frame")
	T.ok(not a.add(_frag(6, 1, 2, PackedByteArray([10]))).is_empty(), "newer frame completes")
	T.ok(a.add(_frag(4, 0, 1, PackedByteArray([3]))).is_empty(), "older than the last shown: dropped")


func test_decode_tiny_jpeg() -> void:
	var jpeg := FileAccess.get_file_as_bytes(ProjectSettings.globalize_path("res://") + "/../fixtures/tiny_frame.jpg")
	var img := VideoReceiver.decode(jpeg)
	T.ok(img != null, "decoded")
	if img:
		T.eq(img.get_size(), Vector2i(64, 36), "size")


func test_patch_basis_forward() -> void:
	var b := HeadPatch.patch_basis(0.0, 0.0, 0.0)
	T.vec_near(-b.z, Vector3(0, 0, -1), 1e-6, "looks along -Z")


func test_patch_basis_pan_left() -> void:
	T.vec_near(-HeadPatch.patch_basis(PI / 2, 0.0, 0.0).z, Vector3(-1, 0, 0), 1e-6, "pan +90 looks left (-X)")
	T.vec_near(-HeadPatch.patch_basis(0.0, 0.0, PI / 2).z, Vector3(-1, 0, 0), 1e-6, "rest yaw adds")


func test_patch_basis_tilt_up() -> void:
	T.ok((-HeadPatch.patch_basis(0.0, deg_to_rad(20), 0.0).z).y > 0.3, "tilt +20 looks up")


func test_ros_frame_to_godot_camera() -> void:
	var b := RigFK.camera_basis(Basis.IDENTITY)  # ROS frame: x forward, y left, z up
	T.vec_near(-b.z, Vector3(0, 0, -1), 1e-6, "camera looks along Godot -Z")
	T.vec_near(b.y, Vector3(0, 1, 0), 1e-6, "up is +Y")
	T.vec_near(RigFK.ros_to_godot(Vector3(0.3, 0.2, 0.1)), Vector3(-0.2, 0.1, -0.3), 1e-6, "vector")


func test_rig_head_camera_height() -> void:
	var fk := RigFK.load_default()
	var t := fk.link_transform("neck_tilt", {"neck_pan": 0.0, "neck_tilt": 0.0})
	T.near(t.origin.z, 0.3027, 0.002, "neck_tilt height (ROS z)")


func test_room_loads() -> void:
	var room := SimRoom.load_room("res://assets/sim_room.json")
	T.eq(room.boxes.size(), 15, "boxes")
	T.eq(room.cylinders.size(), 3, "cylinders")


func test_assembler_resets_after_sender_restart() -> void:
	var a := FrameAssembler.new()
	a.add(_frag(5000, 0, 1, PackedByteArray([1])))
	T.ok(not a.add(_frag(1, 0, 1, PackedByteArray([2]))).is_empty(), "a restarted sender's frame 1 is shown")


func test_decode_queue_one_in_flight_newest_wins() -> void:
	var q := DecodeQueue.new()
	q.offer(0, {"frame_id": 1})
	T.eq(int(q.take(0).frame_id), 1, "first frame starts")
	q.offer(0, {"frame_id": 2})
	q.offer(0, {"frame_id": 3})
	T.ok(q.take(0).is_empty(), "one decode in flight per camera")
	q.done(0)
	T.eq(int(q.take(0).frame_id), 3, "only the newest pending frame is decoded")
	T.ok(q.take(1).is_empty(), "other camera idle")


func test_patch_dims_when_stale() -> void:
	T.near(HeadPatch.dim_for_age(0.1), 1.0, 1e-9, "fresh")
	T.near(HeadPatch.dim_for_age(0.5), 0.35, 1e-9, "stale picture is dimmed")


## On the robot (2026-12-07) the Quest dropped more video fragments than it received: the socket was read once per
## rendered frame, and a 1080p frame is ~175 fragments in a burst. The receiver now drains it on its own thread.
func test_receiver_thread_takes_a_whole_burst() -> void:
	var port := 47911
	var r := VideoReceiver.new()
	T.eq(r.start(port), OK, "bound")
	var tx := PacketPeerUDP.new()
	tx.set_dest_address("127.0.0.1", port)
	var payload := PackedByteArray()
	payload.resize(1232)
	for i in 400:
		tx.put_packet(payload)
	var got := 0
	var t0 := Time.get_ticks_msec()
	while got < 400 and Time.get_ticks_msec() - t0 < 2000:
		got += r.take_inbox().size()
		OS.delay_msec(20)
	r.stop()
	tx.close()
	T.eq(got, 400, "every packet of the burst taken off the socket")
	r.free()


## "It's lagging" (2026-12-08): the log line says where frames are lost — arriving, or decoding on the Quest.
func test_video_stats_line() -> void:
	var s := VideoStats.new()
	for i in 1000:
		s.fragment(0)
	for i in 50:
		s.arrived(0, 200000)
	for i in 20:
		s.shown(0, 40000)
	s.fragment(1)
	s.arrived(1, 3000)
	T.eq(s.line(2.0), "video cam0 500 frags/s, in 25.0 fps × 200 KB, shown 10.0 fps, decode 40 ms"
		+ " · cam1 0 frags/s, in 0.5 fps × 3 KB, shown 0.0 fps", "line")
	T.eq(s.line(2.0), "", "counters reset after each line")


## Every 1080p head frame arrived as 704 KB (2026-12-08), ~3x the Brio's measured JPEG size: is it padding?
func test_jpeg_length_stops_at_the_first_end_marker() -> void:
	T.eq(VideoStats.jpeg_length(PackedByteArray([0xFF, 0xD8, 1, 0xD9, 0xFF, 0xD9, 0, 0, 0xFF, 0xD9])), 6, "padded")
	T.eq(VideoStats.jpeg_length(PackedByteArray([0xFF, 0xD8, 1, 2])), 4, "no end marker: whole buffer")
