## Receives JPEG video fragments on UDP 47111 and decodes them off the main thread.
class_name VideoReceiver
extends Node

signal frame_ready(cam: int, tex: Texture2D, meta: Dictionary)

const VIDEO_PORT := 47111
const RX_RING_BYTES := 1 << 22   # Godot's packet ring: ~25 frames of 1080p
const INBOX_MAX := 4000          # fragments waiting for the main thread (~20 frames of 1080p)

var receiving := false
var _udp := PacketPeerUDP.new()
var _assembler := FrameAssembler.new()
var _queue := DecodeQueue.new()
var _tasks := {}
var _shown := {}
var _textures := {}
var _last_ms := -100000
var _rx_thread: Thread = null
var _rx_running := false
var _rx_mutex := Mutex.new()
var _inbox: Array[PackedByteArray] = []
var _stats := VideoStats.new()
var _stats_ms := 0


static func decode(jpeg: PackedByteArray) -> Image:
	var img := Image.new()
	if img.load_jpg_from_buffer(jpeg) != OK:
		return null
	return img


func _ready() -> void:
	start(VIDEO_PORT)


func _exit_tree() -> void:
	stop()


## The socket is drained every millisecond on its own thread: read once per rendered frame, a 1080p frame's burst of
## ~175 fragments overflowed the OS buffer and the Quest dropped more than it received (robot, 2026-12-07).
func start(port: int) -> Error:
	var err := _udp.bind(port, "*", RX_RING_BYTES)
	if err != OK:
		return err
	_rx_running = true
	_rx_thread = Thread.new()
	_rx_thread.start(_rx_loop)
	return OK


func stop() -> void:
	if _rx_thread == null:
		return
	_rx_running = false
	_rx_thread.wait_to_finish()
	_rx_thread = null
	_udp.close()


## Packets the thread has taken off the socket since the last call (oldest first).
func take_inbox() -> Array[PackedByteArray]:
	_rx_mutex.lock()
	var got := _inbox
	_inbox = []
	_rx_mutex.unlock()
	return got


func _rx_loop() -> void:
	while _rx_running:
		if _udp.get_available_packet_count() == 0:   # also moves what the OS holds into the ring buffer
			OS.delay_usec(1000)
			continue
		var got: Array[PackedByteArray] = []
		while _udp.get_available_packet_count() > 0:
			got.append(_udp.get_packet())
		_rx_mutex.lock()
		_inbox.append_array(got)
		if _inbox.size() > INBOX_MAX:   # the main thread stalled: keep the newest
			_inbox = _inbox.slice(_inbox.size() - INBOX_MAX)
		_rx_mutex.unlock()


func _process(_delta: float) -> void:
	for b in take_inbox():
		var f := GProto.parse_fragment(b)
		if f.is_empty():
			continue
		_stats.fragment(f.cam)
		var done := _assembler.add(f)
		if not done.is_empty():
			_stats.arrived(done.cam, done.jpeg.size(), VideoStats.jpeg_length(done.jpeg))
			_queue.offer(done.cam, done)
	for cam in [0, 1, 2]:
		var id: int = _tasks.get(cam, -1)
		if id >= 0 and WorkerThreadPool.is_task_completed(id):
			WorkerThreadPool.wait_for_task_completion(id)  # releases the task and its bound JPEG
			_tasks[cam] = -1
			_queue.done(cam)
		var next := _queue.take(cam)
		if not next.is_empty():
			_tasks[cam] = WorkerThreadPool.add_task(_decode_task.bind(next))
	receiving = Time.get_ticks_msec() - _last_ms < 500
	if Time.get_ticks_msec() - _stats_ms >= 5000:
		var l := _stats.line((Time.get_ticks_msec() - _stats_ms) / 1000.0)
		_stats_ms = Time.get_ticks_msec()
		if l != "":
			print(l)


func _decode_task(done: Dictionary) -> void:
	var t0 := Time.get_ticks_usec()
	var img := decode(done.jpeg)
	if img:
		call_deferred("_publish", done.cam, img, {"pan": done.pan, "tilt": done.tilt, "frame_id": done.frame_id,
			"t_capture_us": done.t_capture_us, "decode_us": Time.get_ticks_usec() - t0})


func _publish(cam: int, img: Image, meta: Dictionary) -> void:
	if meta.frame_id <= _shown.get(cam, -1) and meta.frame_id + FrameAssembler.RESTART_GAP > _shown.get(cam, -1):
		return
	_shown[cam] = meta.frame_id
	var tex: ImageTexture = _textures.get(cam)
	if tex == null or Vector2i(tex.get_size()) != img.get_size():
		tex = ImageTexture.create_from_image(img)
		_textures[cam] = tex
	else:
		tex.update(img)
	_last_ms = Time.get_ticks_msec()
	_stats.shown(cam, meta.decode_us)
	frame_ready.emit(cam, tex, meta)
