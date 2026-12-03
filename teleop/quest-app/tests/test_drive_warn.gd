extends RefCounted


func test_beep_intervals() -> void:
	T.near(DriveWarn.beep_interval(0), 0.0, 1e-9, "clear: silent")
	T.near(DriveWarn.beep_interval(1), 0.5, 1e-9, "amber")
	T.near(DriveWarn.beep_interval(2), 0.15, 1e-9, "red")
	T.near(DriveWarn.beep_interval(3), -1.0, 1e-9, "stop: continuous")


func test_haptic_sides() -> void:
	T.eq(DriveWarn.haptic(2, 1), {"hand": "left", "amp": 0.6}, "red front-left")
	T.eq(DriveWarn.haptic(3, 2), {"hand": "right", "amp": 1.0}, "stop front-right")
	T.eq(DriveWarn.haptic(2, 5), {"hand": "both", "amp": 0.6}, "lidar: both hands")
	T.eq(DriveWarn.haptic(1, 1), {"hand": "", "amp": 0.0}, "amber: no buzz")


func test_glow_edge() -> void:
	T.eq(DriveWarn.glow_edge(1), "left", "FL")
	T.eq(DriveWarn.glow_edge(3), "left", "BL")
	T.eq(DriveWarn.glow_edge(4), "right", "BR")
	T.eq(DriveWarn.glow_edge(5), "", "lidar")


func test_banner_text() -> void:
	T.eq(DriveWarn.banner(2, 1, 18, false), "Low obstacle front-left · 18 cm · ultrasonic only", "sonar only")
	T.eq(DriveWarn.banner(1, 2, 45, true), "Obstacle front-right · 45 cm", "both see it")
	T.eq(DriveWarn.banner(3, 4, 12, false), "Stopped: low obstacle back-right · 12 cm · ultrasonic only", "stop")
	T.eq(DriveWarn.banner(0, 0, 0, false), "", "clear")
