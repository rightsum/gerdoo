extends RefCounted

var dir := ProjectSettings.globalize_path("res://") + "/../fixtures/"


func _json(name: String) -> Dictionary:
	return JSON.parse_string(FileAccess.get_file_as_string(dir + name + ".json"))


func _bytes(name: String) -> PackedByteArray:
	return FileAccess.get_file_as_bytes(dir + name + ".bin")


func _test_key() -> CryptoKey:
	var k := CryptoKey.new()
	k.load_from_string(FileAccess.get_file_as_string(dir + "pair_test_key.pem"))
	return k


func test_request_matches_python() -> void:
	var j := _json("pair_request")
	var b := GProto.pack_pair_request(j.nonce_hex.hex_decode(), j.pub_pem.to_utf8_buffer(), j.code)
	T.ok(b == _bytes("pair_request"), "bytes equal the Python fixture")


func test_reply_verifies_and_decrypts() -> void:
	var j := _json("pair_reply")
	var r := GProto.unpack_pair_reply(_bytes("pair_reply"))
	T.eq(int(r.status), 0, "ok")
	T.ok(GProto.verify_pair_reply(r, j.code, j.nonce_hex.hex_decode()), "HMAC under the code")
	T.ok(not GProto.verify_pair_reply(r, "654321", j.nonce_hex.hex_decode()), "another code fails")
	T.eq(Crypto.new().decrypt(_test_key(), r.ciphertext).hex_encode(), j.key_hex, "the key decrypts")


func test_robot_hello() -> void:
	var h := GProto.unpack_robot_hello(_bytes("robot_hello"))
	T.eq(h.name, "Gerdoo", "name")
	T.eq(int(h.port), 47100, "port")


func test_pairing_flow_writes_pair_cfg() -> void:
	var j := _json("pair_reply")
	var p := Pairing.new()
	p.cfg_path = "user://test_pair.cfg"
	p.key_override = _test_key()
	p.nonce_override = j.nonce_hex.hex_decode()
	p.start(false)
	p.on_packet(_bytes("robot_hello"), "192.0.2.30")
	T.eq(p.state, Pairing.CODE_ENTRY, "a robot answered: type the code")
	T.eq(p.robot_host, "192.0.2.30", "the robot's address")
	var req := p.submit_code(j.code)
	T.eq(p.state, Pairing.WAITING, "waiting for the robot")
	T.ok(req.slice(0, 4).get_string_from_ascii() == "GDQ1", "a pairing request")
	p.on_packet(_bytes("pair_reply"), "192.0.2.30")
	T.eq(p.state, Pairing.DONE, "paired")
	var cfg := ConfigFile.new()
	T.eq(cfg.load("user://test_pair.cfg"), OK, "pair.cfg written")
	T.eq(str(cfg.get_value("robot", "key_hex", "")), j.key_hex, "the key")
	T.eq(str(cfg.get_value("robot", "host", "")), "192.0.2.30", "the host")
	DirAccess.remove_absolute(ProjectSettings.globalize_path("user://test_pair.cfg"))
	p.free()


func test_wrong_code_reply() -> void:
	var p := Pairing.new()
	p.key_override = _test_key()
	p.start(false)
	p.on_packet(_bytes("robot_hello"), "192.0.2.30")
	p.submit_code("000000")
	var wrong := PackedByteArray("GDR1".to_ascii_buffer())
	wrong.append_array(PackedByteArray([1, 3]))
	wrong.append_array(p.nonce)
	wrong.append_array(PackedByteArray([0, 0]))
	wrong.resize(wrong.size() + 32)
	p.on_packet(wrong, "192.0.2.30")
	T.eq(p.state, Pairing.CODE_ENTRY, "back to the keypad")
	T.ok("3" in p.message, "says how many tries are left")
	p.free()


func test_keypad_builds_a_code() -> void:
	var codes := []
	var k := Keypad.new()
	k.submitted.connect(func(c): codes.append(c))
	k._ready()
	for d in "123456":
		k.press(d)
	k.press("ok")
	T.eq(codes, ["123456"], "six digits then OK")
	k.press("1")
	k.press("del")
	T.eq(k.code, "", "delete")
	k.panel.free()
	k.free()


func test_fingerprint_matches_python() -> void:
	var j := _json("pair_request")
	T.eq(GProto.key_fingerprint(j.pub_pem.to_utf8_buffer()), j.fingerprint, "same 4 digits on both sides")


func test_first_robot_is_pinned_and_the_fingerprint_shown() -> void:
	var j := _json("pair_request")
	var p := Pairing.new()
	p.key_override = _test_key()
	p.start(false)
	p.on_packet(_bytes("robot_hello"), "192.0.2.30")
	p.on_packet(_bytes("robot_hello"), "192.0.2.99")      # another device answering the broadcast
	T.eq(p.robot_host, "192.0.2.30", "the first answer is kept")
	T.ok("192.0.2.30" in p.message, "the robot's address is shown")
	T.ok(j.fingerprint in p.message, "this headset's fingerprint is shown before the code is typed")
	p.free()
