## UDP wire formats shared with teleopd (teleop/teleopd/teleopd/protocol.py). Little-endian.
## Control, state, lidar and settings end with the first 16 bytes of HMAC-SHA256(key, preceding bytes).
class_name GProto
extends RefCounted

const STATE_FIXED := 239
const FRAG_HEADER := 32


## One Crypto for the app's lifetime: on the Quest every Crypto.new() left a /dev/urandom handle open, and with one
## per signed or checked packet (~80/s) the app ran out of file handles in ~4 minutes and was killed (2026-12-07).
static var _crypto: Crypto = null


static func crypto() -> Crypto:
	if _crypto == null:
		_crypto = Crypto.new()
	return _crypto


static func _mac(key: PackedByteArray, body: PackedByteArray) -> PackedByteArray:
	return crypto().hmac_digest(HashingContext.HASH_SHA256, key, body).slice(0, 16)


static func _buf(data := PackedByteArray()) -> StreamPeerBuffer:
	var s := StreamPeerBuffer.new()
	s.big_endian = false
	s.data_array = data
	return s


static func _signed(s: StreamPeerBuffer, key: PackedByteArray) -> PackedByteArray:
	var b := s.data_array
	b.append_array(_mac(key, b))
	return b


static func _body(b: PackedByteArray, key: PackedByteArray, magic: String, min_len: int) -> PackedByteArray:
	if b.size() < min_len + 16 or b.slice(0, 4).get_string_from_ascii() != magic:
		return PackedByteArray()
	var body := b.slice(0, b.size() - 16)
	if _mac(key, body) != b.slice(b.size() - 16):
		return PackedByteArray()
	return body


static func _put_pose(s: StreamPeerBuffer, p: Vector3, q: Quaternion) -> void:
	for v in [p.x, p.y, p.z, q.x, q.y, q.z, q.w]:
		s.put_float(v)


static func pack_control(f: Dictionary, key: PackedByteArray) -> PackedByteArray:
	var s := _buf()
	s.put_data("GDC1".to_ascii_buffer())
	s.put_u32(f.session)
	s.put_u32(f.seq)
	s.put_u32(f.nonce)
	s.put_u64(f.t_quest_us)
	s.put_u16(f.flags)
	s.put_u16(f.buttons)
	_put_pose(s, f.head_pos, f.head_quat)
	_put_pose(s, f.left_pos, f.left_quat)
	_put_pose(s, f.right_pos, f.right_quat)
	for v in [f.l_squeeze, f.r_squeeze, f.l_trigger, f.r_trigger, f.l_stick.x, f.l_stick.y, f.r_stick.x, f.r_stick.y]:
		s.put_float(v)
	return _signed(s, key)


static func _floats(s: StreamPeerBuffer, n: int) -> Array:
	var out := []
	for i in n:
		out.append(s.get_float())
	return out


static func unpack_state(b: PackedByteArray, key: PackedByteArray) -> Dictionary:
	var body := _body(b, key, "GDS1", STATE_FIXED)
	if body.is_empty():
		return {}
	var s := _buf(body)
	s.seek(4)
	var d := {}
	d.seq = s.get_u32()
	d.t_robot_us = s.get_u64()
	d.nonce = s.get_u32()
	d.echo_seq = s.get_u32()
	d.echo_t_quest_us = s.get_u64()
	d.mode = s.get_u8()
	d.neck_follow = s.get_u8()
	d.flags = s.get_u16()
	d.settings_rev = s.get_u16()
	d.match_bits = s.get_u8()
	d.battery_pct = s.get_u8()
	d.progress = s.get_float()
	d.joints = PackedFloat32Array(_floats(s, 18))
	d.ring_L = _floats(s, 7)
	d.ring_R = _floats(s, 7)
	var r := _floats(s, 3)
	d.op_rest_pos = Vector3(r[0], r[1], r[2])
	d.op_rest_yaw = s.get_float()
	d.drive_v = s.get_float()
	d.drive_w = s.get_float()
	d.drive_cap = s.get_float()
	d.sonar_cm = [s.get_u16(), s.get_u16(), s.get_u16(), s.get_u16()]
	d.lidar_min_cm = s.get_u16()
	d.lidar_min_bearing_deg = s.get_16()
	d.assist_level = s.get_u8()
	d.assist_side = s.get_u8()
	d.battery_mode = s.get_u8()
	var note_len := s.get_u8()
	d.base_x = s.get_float()
	d.base_y = s.get_float()
	d.base_yaw = s.get_float()
	d.note_id = s.get_u16()
	d.rec_state = s.get_u8()
	d.rec_task = s.get_u8()
	d.rec_saved = s.get_u16()
	d.rec_seconds = s.get_float()
	d.rec_saving = s.get_u8()
	if body.size() != STATE_FIXED + note_len:
		return {}
	d.note = body.slice(STATE_FIXED, STATE_FIXED + note_len).get_string_from_utf8()
	return d


## The recording task list (teleopd sends it once a second): {seq, dataset, tasks: Array[String]}.
static func unpack_tasks(b: PackedByteArray, key: PackedByteArray) -> Dictionary:
	var body := _body(b, key, "GDT1", 10)
	if body.is_empty():
		return {}
	var s := _buf(body)
	s.seek(4)
	var seq := s.get_u32()
	var n := s.get_u8()
	var k := 9
	var out: Array[String] = []
	for i in n + 1:
		if k >= body.size():
			return {}
		var ln := body[k]
		if k + 1 + ln > body.size():
			return {}
		out.append(body.slice(k + 1, k + 1 + ln).get_string_from_utf8())
		k += 1 + ln
	if k != body.size():
		return {}
	return {"seq": seq, "dataset": out[0], "tasks": out.slice(1)}


## A menu page of the web panel's slow controls: {seq, page, waiting, items: Array[Dictionary]}.
static func unpack_menu(b: PackedByteArray, key: PackedByteArray) -> Dictionary:
	var body := _body(b, key, "GDM1", 12)
	if body.is_empty():
		return {}
	var s := _buf(body)
	s.seek(4)
	var seq := s.get_u32()
	var flags := s.get_u8()
	var n := s.get_u8()
	if 10 + n + 2 > body.size():
		return {}
	var page := body.slice(10, 10 + n).get_string_from_utf8()
	s.seek(10 + n)
	var ln := s.get_u16()
	if 12 + n + ln != body.size():
		return {}
	var items = JSON.parse_string(body.slice(12 + n).get_string_from_utf8())
	if not items is Array:
		return {}
	return {"seq": seq, "page": page, "waiting": flags & 1 == 1, "items": items}


static func pack_action(f: Dictionary, key: PackedByteArray) -> PackedByteArray:
	var s := _buf()
	var name: PackedByteArray = String(f.page).to_utf8_buffer()
	s.put_data("GDA1".to_ascii_buffer())
	s.put_u32(f.session)
	s.put_u32(f.seq)
	s.put_u32(f.nonce)
	s.put_float(f.value)
	s.put_u8(f.item)
	s.put_u8(name.size())
	s.put_data(name)
	return _signed(s, key)


# ---- pairing (spec 6.9): before a key exists; the one-time code on the robot's screen authenticates ----
static func _code_mac(code: String, data: PackedByteArray) -> PackedByteArray:
	return crypto().hmac_digest(HashingContext.HASH_SHA256, code.to_utf8_buffer(), data)


static func pack_discover(id: PackedByteArray) -> PackedByteArray:
	var b := "GDD1".to_ascii_buffer()
	var pad := id.slice(0, 16)
	pad.resize(16)
	b.append_array(pad)
	return b


static func unpack_robot_hello(b: PackedByteArray) -> Dictionary:
	if b.size() < 7 or b.slice(0, 4).get_string_from_ascii() != "GDD2" or b.size() != 7 + b[4]:
		return {}
	return {"name": b.slice(5, 5 + b[4]).get_string_from_utf8(), "port": b[5 + b[4]] | (b[6 + b[4]] << 8)}


static func pack_pair_request(nonce: PackedByteArray, pem: PackedByteArray, code: String) -> PackedByteArray:
	var s := _buf()
	s.put_data("GDQ1".to_ascii_buffer())
	s.put_data(nonce)
	s.put_u16(pem.size())
	s.put_data(pem)
	var signed := "GDQ1".to_ascii_buffer()
	signed.append_array(nonce)
	signed.append_array(pem)
	var b := s.data_array
	b.append_array(_code_mac(code, signed))
	return b


static func unpack_pair_reply(b: PackedByteArray) -> Dictionary:
	if b.size() < 24 + 32 or b.slice(0, 4).get_string_from_ascii() != "GDR1":
		return {}
	var n := b[22] | (b[23] << 8)
	if b.size() != 24 + n + 32:
		return {}
	return {"status": b[4], "tries_left": b[5], "nonce": b.slice(6, 22), "ciphertext": b.slice(24, 24 + n),
		"mac": b.slice(b.size() - 32)}


## 4 digits from a public key, shown in the headset and on the robot's screen to compare (teleopd key_fingerprint).
static func key_fingerprint(pem: PackedByteArray) -> String:
	var h := HashingContext.new()
	h.start(HashingContext.HASH_SHA256)
	h.update(pem)
	var d := h.finish()
	return "%04d" % (((d[0] << 8) | d[1]) % 10000)


static func verify_pair_reply(r: Dictionary, code: String, nonce: PackedByteArray) -> bool:
	var signed := "GDR1".to_ascii_buffer()
	signed.append_array(nonce)
	signed.append_array(r.ciphertext)
	return r.nonce == nonce and r.mac == _code_mac(code, signed)


static func unpack_lidar(b: PackedByteArray, key: PackedByteArray) -> Dictionary:
	var body := _body(b, key, "GDL1", 18)
	if body.is_empty():
		return {}
	var s := _buf(body)
	s.seek(4)
	var d := {"seq": s.get_u32(), "t_us": s.get_u64()}
	var n := s.get_u16()
	if body.size() != 18 + 2 * n:
		return {}
	var r := PackedInt32Array()
	r.resize(n)
	for i in n:
		r[i] = s.get_u16()
	d.ranges_mm = r
	return d


static func pack_settings(f: Dictionary, key: PackedByteArray) -> PackedByteArray:
	var s := _buf()
	s.put_data("GDP1".to_ascii_buffer())
	s.put_u32(f.session)
	s.put_u32(f.seq)
	s.put_u32(f.nonce)
	s.put_u16(f.rev)
	var keys: Array = f.values.keys()
	keys.sort()
	s.put_u8(keys.size())
	for k in keys:
		s.put_u8(k)
		s.put_float(f.values[k])
	return _signed(s, key)


static func parse_fragment(b: PackedByteArray) -> Dictionary:
	if b.size() < FRAG_HEADER or b.slice(0, 4).get_string_from_ascii() != "GDV1":
		return {}
	var s := _buf(b)
	s.seek(4)
	var d := {"cam": s.get_u8()}
	s.get_u8()
	d.frag_idx = s.get_u16()
	d.frag_count = s.get_u16()
	var n := s.get_u16()
	d.frame_id = s.get_u32()
	d.t_capture_us = s.get_u64()
	d.pan = s.get_float()
	d.tilt = s.get_float()
	if b.size() != FRAG_HEADER + n or d.frag_idx >= d.frag_count:
		return {}
	d.payload = b.slice(FRAG_HEADER)
	return d
