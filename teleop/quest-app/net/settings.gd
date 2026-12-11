## Operator settings sent to teleopd (keys and ranges as teleopd/protocol.py SETTING_RANGES).
class_name Settings
extends RefCounted

const ARM_SCALE := 1
const MAX_JOINT_SPEED := 2
const GRIP_FORCE_CAP := 3
const STRENGTH := 4
const DRIVE_ASSIST := 5
const TASK := 7   # recording task index (6 was the max drive speed: the gear sets it now, see teleopd)
const RANGES := {1: [0.5, 1.5], 2: [30.0, 270.0], 3: [0.1, 1.0], 4: [0.3, 1.0], 5: [0.0, 2.0], 7: [0.0, 31.0]}

var values := {1: 1.0, 2: 90.0, 3: 0.4, 4: 0.6, 5: 2.0, 7: 0.0}
var rev := 1


func set_value(key: int, v: float) -> void:
	var r: Array = RANGES[key]
	var c := clampf(v, r[0], r[1])
	if key == DRIVE_ASSIST or key == TASK:
		c = roundf(c)
	if not is_equal_approx(values[key], c):
		values[key] = c
		rev = (rev % 65535) + 1


func packet_values() -> Dictionary:
	return values.duplicate()


func acked(rev_from_state: int) -> bool:
	return rev_from_state == rev
