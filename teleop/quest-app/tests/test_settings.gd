extends RefCounted


func test_defaults_match_teleopd() -> void:
	var s := Settings.new()
	T.eq(s.packet_values(), {1: 1.0, 2: 90.0, 3: 0.4, 4: 0.6, 5: 2.0, 7: 0.0}, "defaults (no 6: the gear sets the speed)")


func test_clamps() -> void:
	var s := Settings.new()
	s.set_value(Settings.ARM_SCALE, 3.0)
	T.near(s.packet_values()[1], 1.5, 1e-9, "scale clamped to 1.5")
	s.set_value(Settings.DRIVE_ASSIST, -4.0)
	T.near(s.packet_values()[5], 0.0, 1e-9, "assist clamped to off")


func test_rev_bumps() -> void:
	var s := Settings.new()
	var r := s.rev
	s.set_value(Settings.GRIP_FORCE_CAP, 0.5)
	T.eq(s.rev, r + 1, "rev +1")
	s.set_value(Settings.GRIP_FORCE_CAP, 0.5)
	T.eq(s.rev, r + 1, "same value: no bump")


func test_ack() -> void:
	var s := Settings.new()
	s.set_value(Settings.GRIP_FORCE_CAP, 0.5)
	T.ok(not s.acked(0), "not acked yet")
	T.ok(s.acked(s.rev), "acked when the state echoes the rev")


func test_pointer_hit_uv() -> void:
	var panel := Transform3D(Basis.IDENTITY, Vector3(0, 1.5, -2))  # facing +Z, 1.0 x 0.5 m
	var uv := Pointer.hit_uv(Vector3(0, 1.5, 0), Vector3(0, 0, -1), panel, Vector2(1.0, 0.5))
	T.ok(uv.is_equal_approx(Vector2(0.5, 0.5)), "centre: %s" % uv)
	uv = Pointer.hit_uv(Vector3(-0.25, 1.625, 0), Vector3(0, 0, -1), panel, Vector2(1.0, 0.5))
	T.ok(uv.is_equal_approx(Vector2(0.25, 0.25)), "upper-left quarter: %s" % uv)
	T.eq(Pointer.hit_uv(Vector3(2, 1.5, 0), Vector3(0, 0, -1), panel, Vector2(1.0, 0.5)), Vector2(-1, -1), "miss")
	T.eq(Pointer.hit_uv(Vector3(0, 1.5, 0), Vector3(0, 0, 1), panel, Vector2(1.0, 0.5)), Vector2(-1, -1), "behind")


func test_task_index_setting() -> void:
	var s := Settings.new()
	s.set_value(Settings.TASK, 40.0)
	T.near(s.packet_values()[7], 31.0, 1e-9, "task index clamped to 31")
	s.set_value(Settings.TASK, 1.4)
	T.near(s.packet_values()[7], 1.0, 1e-9, "whole numbers")
