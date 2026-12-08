## The app's UDP link to teleopd: sends control and settings, receives state and LiDAR.
## Pairing comes from user://pair.cfg ([robot] host, port, key_hex), pushed with adb (see teleop/README.md).
class_name RobotLink
extends Node

signal state_received(s: Dictionary)
signal lidar_received(ranges_mm: PackedInt32Array)
signal note_received(id: int, text: String)
signal tasks_received(t: Dictionary)
signal menu_received(m: Dictionary)

const STATE_PORT := 47110

var host := ""
var port := 47100
var key := PackedByteArray()
var session := 0
var seq := 0
var nonce := 0
var connected := false
var rtt_ms := -1.0
var last_state: Dictionary = {}
var last_tasks: Dictionary = {}   # {dataset, tasks} from GDT1
var menu_pages: Dictionary = {}   # page name -> {items, waiting} from GDM1
var _udp := PacketPeerUDP.new()
var _last_state_ms := -100000
var _last_note := -1


func _ready() -> void:
	if key.is_empty():
		load_pair_cfg()


func load_pair_cfg(path := "user://pair.cfg") -> bool:
	var cfg := ConfigFile.new()
	if cfg.load(path) != OK:
		return false
	return configure(str(cfg.get_value("robot", "host", "")), int(cfg.get_value("robot", "port", 47100)),
		str(cfg.get_value("robot", "key_hex", "")).hex_decode())


func configure(h: String, p: int, k: PackedByteArray, state_port := STATE_PORT) -> bool:
	host = h
	port = p
	key = k
	session = randi()
	seq = 0
	_udp.close()
	if _udp.bind(state_port) != OK:
		return false
	_udp.set_dest_address(host, port)
	return true


func is_paired() -> bool:
	return not key.is_empty() and host != ""


func send_control(f: Dictionary) -> void:
	if not is_paired():
		return
	seq += 1
	f.session = session
	f.seq = seq
	f.nonce = nonce
	f.t_quest_us = Time.get_ticks_usec()
	_udp.put_packet(GProto.pack_control(f, key))


func send_settings(rev: int, values: Dictionary) -> void:
	if not is_paired():
		return
	seq += 1
	_udp.put_packet(GProto.pack_settings({"session": session, "seq": seq, "nonce": nonce, "rev": rev,
		"values": values}, key))


func send_action(page: String, item: int, value: float) -> void:
	if not is_paired():
		return
	seq += 1
	_udp.put_packet(GProto.pack_action({"session": session, "seq": seq, "nonce": nonce, "page": page, "item": item,
		"value": value}, key))


func poll() -> void:
	while _udp.get_available_packet_count() > 0:
		var b := _udp.get_packet()
		if b.size() < 4:
			continue
		var magic := b.slice(0, 4).get_string_from_ascii()
		if magic == "GDS1":
			var s := GProto.unpack_state(b, key)
			if s.is_empty():
				continue
			nonce = s.nonce
			last_state = s
			_last_state_ms = Time.get_ticks_msec()
			if s.echo_t_quest_us > 0:
				rtt_ms = (Time.get_ticks_usec() - s.echo_t_quest_us) / 1000.0
			state_received.emit(s)
			if s.note_id != 0 and s.note_id != _last_note:
				_last_note = s.note_id
				note_received.emit(s.note_id, s.note)
		elif magic == "GDM1":
			var m := GProto.unpack_menu(b, key)
			if not m.is_empty():
				menu_pages[m.page] = m
				menu_received.emit(m)
		elif magic == "GDT1":
			var t := GProto.unpack_tasks(b, key)
			if not t.is_empty():
				last_tasks = t
				tasks_received.emit(t)
		elif magic == "GDL1":
			var l := GProto.unpack_lidar(b, key)
			if not l.is_empty():
				lidar_received.emit(l.ranges_mm)
	connected = Time.get_ticks_msec() - _last_state_ms < 500


func _process(_delta: float) -> void:
	poll()


func close() -> void:
	_udp.close()
