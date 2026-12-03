## Reassembles video fragments into JPEG frames. Newest frame wins: a newer frame id abandons an older
## partial frame, and anything not newer than the last completed frame is dropped.
class_name FrameAssembler
extends RefCounted

var _cur := {}
var _last := {}


const RESTART_GAP := 1000  # a frame id this far below the last shown means the sender restarted


func add(f: Dictionary) -> Dictionary:
	var cam: int = f.cam
	if _last.has(cam) and f.frame_id + RESTART_GAP < _last[cam]:
		_last.erase(cam)
		_cur.erase(cam)
	if _last.has(cam) and f.frame_id <= _last[cam]:
		return {}
	var c = _cur.get(cam)
	if c == null or f.frame_id > c.id:
		c = {"id": f.frame_id, "count": f.frag_count, "parts": [], "got": 0, "meta": f}
		c.parts.resize(f.frag_count)
		_cur[cam] = c
	elif f.frame_id < c.id:
		return {}
	if f.frag_idx >= c.count or c.parts[f.frag_idx] != null:
		return {}
	c.parts[f.frag_idx] = f.payload
	c.got += 1
	if c.got < c.count:
		return {}
	var jpeg := PackedByteArray()
	for p in c.parts:
		jpeg.append_array(p)
	_last[cam] = c.id
	_cur.erase(cam)
	return {"cam": cam, "frame_id": c.id, "t_capture_us": c.meta.t_capture_us, "pan": c.meta.pan,
		"tilt": c.meta.tilt, "jpeg": jpeg}
