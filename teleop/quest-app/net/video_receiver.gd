## Receives JPEG video fragments on UDP 47111 and decodes them off the main thread.
class_name VideoReceiver
extends Node

signal frame_ready(cam: int, tex: Texture2D, meta: Dictionary)

const VIDEO_PORT := 47111

var receiving := false
var _udp := PacketPeerUDP.new()
var _assembler := FrameAssembler.new()
var _textures := {}
var _last_ms := -100000


static func decode(jpeg: PackedByteArray) -> Image:
	var img := Image.new()
	if img.load_jpg_from_buffer(jpeg) != OK:
		return null
	return img


func _ready() -> void:
	_udp.bind(VIDEO_PORT)


func _process(_delta: float) -> void:
	while _udp.get_available_packet_count() > 0:
		var f := GProto.parse_fragment(_udp.get_packet())
		if f.is_empty():
			continue
		var done := _assembler.add(f)
		if not done.is_empty():
			WorkerThreadPool.add_task(_decode_task.bind(done))
	receiving = Time.get_ticks_msec() - _last_ms < 500


func _decode_task(done: Dictionary) -> void:
	var img := decode(done.jpeg)
	if img:
		call_deferred("_publish", done.cam, img, {"pan": done.pan, "tilt": done.tilt, "frame_id": done.frame_id,
			"t_capture_us": done.t_capture_us})


func _publish(cam: int, img: Image, meta: Dictionary) -> void:
	var tex: ImageTexture = _textures.get(cam)
	if tex == null or Vector2i(tex.get_size()) != img.get_size():
		tex = ImageTexture.create_from_image(img)
		_textures[cam] = tex
	else:
		tex.update(img)
	_last_ms = Time.get_ticks_msec()
	frame_ready.emit(cam, tex, meta)
