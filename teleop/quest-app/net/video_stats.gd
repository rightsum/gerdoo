## Per-camera counts between log lines: fragments, frames that arrived whole (and their mean size), frames shown, and
## mean decode time.
## Tells a slow network from a slow decode on the Quest (adb logcat -s godot).
class_name VideoStats
extends RefCounted

var _frags := {}
var _in := {}
var _bytes := {}
var _jpeg_bytes := {}
var _shown := {}
var _decode_us := {}


func fragment(cam: int) -> void:
	_frags[cam] = _frags.get(cam, 0) + 1


## Bytes up to and including the first end-of-image marker (FF D9); the whole buffer when there is none.
static func jpeg_length(b: PackedByteArray) -> int:
	var i := b.find(0xD9, 1)
	while i > 0:
		if b[i - 1] == 0xFF:
			return i + 1
		i = b.find(0xD9, i + 1)
	return b.size()


func arrived(cam: int, size: int, jpeg_size: int = -1) -> void:
	_in[cam] = _in.get(cam, 0) + 1
	_bytes[cam] = _bytes.get(cam, 0) + size
	_jpeg_bytes[cam] = _jpeg_bytes.get(cam, 0) + (size if jpeg_size < 0 else jpeg_size)


func shown(cam: int, decode_us: int) -> void:
	_shown[cam] = _shown.get(cam, 0) + 1
	_decode_us[cam] = _decode_us.get(cam, 0) + decode_us


## One line for the last `seconds`, then the counters start over ("" when nothing arrived).
func line(seconds: float) -> String:
	var cams := _frags.keys()
	cams.sort()
	var parts: Array[String] = []
	for cam in cams:
		var n: int = _shown.get(cam, 0)
		var k: int = _in.get(cam, 0)
		var p := "cam%d %d frags/s, in %.1f fps" % [cam, int(_frags[cam] / seconds), k / seconds]
		if k > 0:
			p += " × %d KB" % roundi(_bytes[cam] / 1000.0 / k)
			if _jpeg_bytes[cam] != _bytes[cam]:
				p += " (JPEG %d KB)" % roundi(_jpeg_bytes[cam] / 1000.0 / k)
		p += ", shown %.1f fps" % (n / seconds)
		if n > 0:
			p += ", decode %d ms" % roundi(_decode_us[cam] / 1000.0 / n)
		parts.append(p)
	_frags.clear()
	_in.clear()
	_bytes.clear()
	_jpeg_bytes.clear()
	_shown.clear()
	_decode_us.clear()
	return "" if parts.is_empty() else "video " + " · ".join(parts)
