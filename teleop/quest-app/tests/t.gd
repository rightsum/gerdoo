## Tiny assertion helpers for the headless test runner (tests/run_tests.gd).
class_name T
extends RefCounted

static var failures: Array[String] = []


static func reset() -> void:
	failures.clear()


static func _fail(msg: String) -> void:
	failures.append(msg)


static func eq(a, b, msg := "") -> void:
	if typeof(a) != typeof(b) or a != b:
		_fail("%s expected %s, got %s" % [msg, str(b), str(a)])


static func near(a: float, b: float, tol: float, msg := "") -> void:
	if absf(a - b) > tol:
		_fail("%s expected %f ± %f, got %f" % [msg, b, tol, a])


static func vec_near(a: Vector3, b: Vector3, tol: float, msg := "") -> void:
	if a.distance_to(b) > tol:
		_fail("%s expected %s ± %f, got %s" % [msg, str(b), tol, str(a)])


static func ok(cond: bool, msg := "") -> void:
	if not cond:
		_fail("%s expected true" % msg)
