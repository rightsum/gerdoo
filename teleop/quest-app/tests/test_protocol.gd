extends RefCounted

var dir := ProjectSettings.globalize_path("res://") + "/../fixtures/"


func _bytes(name: String) -> PackedByteArray:
	return FileAccess.get_file_as_bytes(dir + name + ".bin")


func _json(name: String) -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(dir + name + ".json"))


func _key() -> PackedByteArray:
	return FileAccess.get_file_as_string(dir + "key.hex").strip_edges().hex_decode()


func _v3(a: Array) -> Vector3:
	return Vector3(a[0], a[1], a[2])


func _q(a: Array) -> Quaternion:
	return Quaternion(a[0], a[1], a[2], a[3])


func test_control_matches_fixture() -> void:
	var j := _json("control")
	var f := {
		"session": int(j.session), "seq": int(j.seq), "nonce": int(j.nonce), "t_quest_us": int(j.t_quest_us),
		"flags": int(j.flags), "buttons": int(j.buttons),
		"head_pos": _v3(j.head_pos), "head_quat": _q(j.head_quat), "left_pos": _v3(j.left_pos),
		"left_quat": _q(j.left_quat), "right_pos": _v3(j.right_pos), "right_quat": _q(j.right_quat),
		"l_squeeze": j.l_squeeze, "r_squeeze": j.r_squeeze, "l_trigger": j.l_trigger, "r_trigger": j.r_trigger,
		"l_stick": Vector2(j.l_stick[0], j.l_stick[1]), "r_stick": Vector2(j.r_stick[0], j.r_stick[1]),
	}
	var b := GProto.pack_control(f, _key())
	T.eq(b.size(), 160, "size")
	T.ok(b == _bytes("control"), "bytes equal the Python fixture")


func test_state_fixture_unpacks() -> void:
	var j := _json("state")
	var s := GProto.unpack_state(_bytes("state"), _key())
	T.ok(not s.is_empty(), "unpacked")
	for k in ["seq", "nonce", "echo_seq", "echo_t_quest_us", "mode", "neck_follow", "flags", "settings_rev",
			"match_bits", "battery_pct", "lidar_min_cm", "lidar_min_bearing_deg", "assist_level", "assist_side",
			"battery_mode", "note_id", "rec_state", "rec_task", "rec_saved", "rec_saving"]:
		T.eq(int(s[k]), int(j[k]), k)
	T.near(s.rec_seconds, j.rec_seconds, 1e-5, "rec_seconds")
	for k in ["progress", "op_rest_yaw", "drive_v", "drive_w", "drive_cap", "base_x", "base_y", "base_yaw"]:
		T.near(s[k], j[k], 1e-5, k)
	T.eq(s.joints.size(), 18, "joints")
	for i in 18:
		T.near(s.joints[i], j.joints[i], 1e-5, "joint %d" % i)
	for i in 7:
		T.near(s.ring_L[i], j.ring_L[i], 1e-5, "ring_L")
		T.near(s.ring_R[i], j.ring_R[i], 1e-5, "ring_R")
	for i in 4:
		T.eq(int(s.sonar_cm[i]), int(j.sonar_cm[i]), "sonar")
	T.vec_near(s.op_rest_pos, _v3(j.op_rest_pos), 1e-5, "op_rest_pos")
	T.eq(s.note, j.note, "note")


func test_bad_hmac_empty() -> void:
	var b := _bytes("state")
	b[50] = b[50] ^ 1
	T.ok(GProto.unpack_state(b, _key()).is_empty(), "tampered state refused")
	var other := PackedByteArray()
	other.resize(32)
	other.fill(0x22)
	T.ok(GProto.unpack_state(_bytes("state"), other).is_empty(), "wrong key refused")


func test_lidar_fixture() -> void:
	var j := _json("lidar")
	var l := GProto.unpack_lidar(_bytes("lidar"), _key())
	T.eq(int(l.seq), int(j.seq), "seq")
	T.eq(l.ranges_mm.size(), 360, "count")
	T.eq(int(l.ranges_mm[100]), int(j.ranges_mm[100]), "range 100")


func test_settings_matches_fixture() -> void:
	var j := _json("settings")
	var values := {}
	for k in j.values:
		values[int(k)] = j.values[k]
	var b := GProto.pack_settings({"session": int(j.session), "seq": int(j.seq), "nonce": int(j.nonce),
		"rev": int(j.rev), "values": values}, _key())
	T.ok(b == _bytes("settings"), "bytes equal the Python fixture")


func test_video_fragment_fixture() -> void:
	var j := _json("video")
	var f := GProto.parse_fragment(_bytes("video"))
	for k in ["cam", "frag_idx", "frag_count", "frame_id", "t_capture_us"]:
		T.eq(int(f[k]), int(j[k]), k)
	T.near(f.pan, j.pan, 1e-6, "pan")
	T.near(f.tilt, j.tilt, 1e-6, "tilt")
	T.eq(f.payload.size(), int(j.payload_len), "payload")


func test_link_loopback() -> void:
	var link: RobotLink = RobotLink.new()
	var got := []
	link.state_received.connect(func(s): got.append(s))
	T.ok(link.configure("127.0.0.1", 47199, _key(), 47198), "bind")
	var tx := PacketPeerUDP.new()
	tx.set_dest_address("127.0.0.1", 47198)
	tx.put_packet(_bytes("state"))
	for i in 50:
		OS.delay_msec(2)
		link.poll()
		if not got.is_empty():
			break
	T.eq(got.size(), 1, "one state received")
	if not got.is_empty():
		T.eq(int(got[0].nonce), int(_json("state").nonce), "nonce")
		T.eq(link.nonce, int(_json("state").nonce), "link keeps the latest nonce")
	link.close()
	link.free()


func test_tasks_fixture_unpacks() -> void:
	var j := _json("tasks")
	var t := GProto.unpack_tasks(_bytes("tasks"), _key())
	T.ok(not t.is_empty(), "unpacked")
	T.eq(int(t.seq), int(j.seq), "seq")
	T.eq(t.dataset, j.dataset, "dataset")
	T.eq(t.tasks.size(), j.tasks.size(), "task count")
	T.eq(t.tasks[1], j.tasks[1], "task text")
	var bad := _bytes("tasks")
	bad[bad.size() - 1] ^= 1
	T.ok(GProto.unpack_tasks(bad, _key()).is_empty(), "bad tag rejected")


func test_menu_fixture_unpacks() -> void:
	var j := _json("menu")
	var m := GProto.unpack_menu(_bytes("menu"), _key())
	T.ok(not m.is_empty(), "unpacked")
	T.eq(m.page, j.page, "page")
	T.eq(m.items.size(), j.items.size(), "items")
	T.eq(m.items[1].label, "Level", "item label")
	T.eq(int(m.items[1].value), 40, "item value")
	T.ok(not m.waiting, "not waiting")


func test_action_matches_fixture() -> void:
	var j := _json("action")
	var b := GProto.pack_action({"session": int(j.session), "seq": int(j.seq), "nonce": int(j.nonce),
		"page": j.page, "item": int(j.item), "value": float(j.value)}, _key())
	T.ok(b == _bytes("action"), "bytes equal the Python fixture")

