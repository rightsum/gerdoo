extends RefCounted


func test_ring_world_forward() -> void:
	var p := Rings.ring_world(Vector3(0.3, 0.0, -0.18), Vector3(0, 1.2, 0), 0.0)
	T.vec_near(p, Vector3(0, 1.02, -0.3), 1e-6, "0.3 m ahead, 0.18 m below the head")


func test_ring_world_yawed() -> void:
	var p := Rings.ring_world(Vector3(0.3, 0.0, 0.0), Vector3.ZERO, PI / 2)
	T.vec_near(p, Vector3(-0.3, 0, 0), 1e-6, "rest yaw +90: ahead is -X")


func test_offset_words() -> void:
	var ring := Vector3(0, 1.0, -0.3)
	T.eq(Rings.offset_words(ring + Vector3(0, 0.04, 0.005), ring, 0.0), "4 cm too high", "up")
	T.eq(Rings.offset_words(ring + Vector3(-0.06, 0, 0), ring, 0.0), "6 cm too far left", "left")
	T.eq(Rings.offset_words(ring + Vector3(0, 0, -0.05), ring, 0.0), "5 cm too far forward", "forward")
	T.eq(Rings.offset_words(ring + Vector3(0, 0, 0.05), ring, 0.0), "5 cm too close", "close")
	T.eq(Rings.offset_words(ring + Vector3(0.05, 0, 0), ring, PI / 2), "5 cm too close", "yawed operator")


func test_step_states() -> void:
	T.eq(Rings.step_states(1, 0.0), ["now", "later", "later", "later"], "unfolding")
	T.eq(Rings.step_states(2, 0.0), ["done", "now", "later", "later"], "matching")
	T.eq(Rings.step_states(2, 0.5), ["done", "done", "now", "later"], "holding still")
	T.eq(Rings.step_states(3, 0.2), ["done", "done", "done", "now"], "ramping")
