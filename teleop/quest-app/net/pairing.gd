## Pairing with Gerdoo by the code on its touchscreen (spec 6.9), for a headset with no pair.cfg yet.
## Broadcast GDD1 until the robot answers (GDD2), take the code from the keypad, send our RSA public key with an
## HMAC under the code (GDQ1), and on GDR1 check the robot's HMAC, decrypt the key and write user://pair.cfg.
class_name Pairing
extends Node

signal paired
signal changed

const IDLE := 0
const DISCOVERING := 1
const CODE_ENTRY := 2
const WAITING := 3
const DONE := 4
const ROBOT_PORT := 47100
const LISTEN_PORT := 47110

var state := IDLE
var message := ""
var robot_host := ""
var robot_port := ROBOT_PORT
var nonce := PackedByteArray()
var cfg_path := "user://pair.cfg"
var key_override: CryptoKey   # tests
var nonce_override := PackedByteArray()   # tests
var _key: CryptoKey
var _code := ""
var _udp := PacketPeerUDP.new()
var _next_ms := 0
var _sent_ms := 0


func start(listen := true) -> void:
	_udp.close()
	if not listen:   # tests: the state machine without a socket
		_to(DISCOVERING, "Looking for Gerdoo on this network…")
		return
	_udp.set_broadcast_enabled(true)
	if _udp.bind(LISTEN_PORT) != OK:
		_to(IDLE, "Pairing: port %d is busy" % LISTEN_PORT)
		return
	_to(DISCOVERING, "Looking for Gerdoo on this network…")


func _to(s: int, text: String) -> void:
	state = s
	message = text
	changed.emit()


func _process(_delta: float) -> void:
	if state == IDLE or state == DONE:
		return
	var now := Time.get_ticks_msec()
	if state == DISCOVERING and now >= _next_ms:
		_next_ms = now + 1000
		_udp.set_dest_address("255.255.255.255", ROBOT_PORT)
		_udp.put_packet(GProto.pack_discover(Crypto.new().generate_random_bytes(16)))
	if state == WAITING and now - _sent_ms > 5000:
		_to(CODE_ENTRY, "No answer from Gerdoo. Check the code and try again.")
	while _udp.get_available_packet_count() > 0:
		var b := _udp.get_packet()
		on_packet(b, _udp.get_packet_ip())


func on_packet(b: PackedByteArray, ip: String) -> void:
	if b.size() < 4:
		return
	var magic := b.slice(0, 4).get_string_from_ascii()
	if magic == "GDD2" and state in [DISCOVERING, CODE_ENTRY]:
		var h := GProto.unpack_robot_hello(b)
		if h.is_empty():
			return
		robot_host = ip
		robot_port = int(h.port)
		if state == DISCOVERING:
			_to(CODE_ENTRY, "Type the code on %s's screen" % h.name)
	elif magic == "GDR1" and state == WAITING and ip == robot_host:
		var r := GProto.unpack_pair_reply(b)
		if r.is_empty() or r.nonce != nonce:
			return
		if int(r.status) == 0 and GProto.verify_pair_reply(r, _code, nonce):
			var k := Crypto.new().decrypt(_key, r.ciphertext)
			if k.size() == 32:
				_write_cfg(k)
				_udp.close()
				_to(DONE, "Paired with Gerdoo")
				paired.emit()
				return
			_to(CODE_ENTRY, "Pairing failed. Try again.")
		elif int(r.status) == 1:
			_to(CODE_ENTRY, "Wrong code: %d tries left" % int(r.tries_left))
		else:
			_to(DISCOVERING, "That code is no longer valid: Gerdoo shows a new one")


## Sends the pairing request for a typed code; returns its bytes (for tests).
func submit_code(code: String) -> PackedByteArray:
	if robot_host == "":
		return PackedByteArray()
	_code = code
	if _key == null:
		_key = key_override if key_override else Crypto.new().generate_rsa(2048)
	nonce = nonce_override if nonce_override.size() == 16 else Crypto.new().generate_random_bytes(16)
	var req := GProto.pack_pair_request(nonce, _key.save_to_string(true).to_utf8_buffer(), code)
	if _udp.is_bound():
		_udp.set_dest_address(robot_host, robot_port)
		_udp.put_packet(req)
	_sent_ms = Time.get_ticks_msec()
	_to(WAITING, "Pairing…")
	return req


func _write_cfg(k: PackedByteArray) -> void:
	var cfg := ConfigFile.new()
	cfg.set_value("robot", "host", robot_host)
	cfg.set_value("robot", "port", robot_port)
	cfg.set_value("robot", "key_hex", k.hex_encode())
	cfg.save(cfg_path)
