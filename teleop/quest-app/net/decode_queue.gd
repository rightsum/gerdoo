## One JPEG decode in flight per camera; while it runs only the newest arriving frame is kept.
class_name DecodeQueue
extends RefCounted

var _pending := {}
var _busy := {}


func offer(cam: int, frame: Dictionary) -> void:
	_pending[cam] = frame


func take(cam: int) -> Dictionary:
	if _busy.get(cam, false) or not _pending.has(cam):
		return {}
	_busy[cam] = true
	var f: Dictionary = _pending[cam]
	_pending.erase(cam)
	return f


func done(cam: int) -> void:
	_busy[cam] = false
