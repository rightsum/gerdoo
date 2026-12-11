extends RefCounted


func test_pack_buttons() -> void:
	T.eq(InputReader.pack_buttons({"x": true, "b": true, "r_click": true}), 0x29, "bits 0, 3, 5")
	T.eq(InputReader.pack_buttons({}), 0, "none")
	T.eq(InputReader.pack_buttons({"x": true, "y": true, "a": true, "b": true, "l_click": true, "r_click": true,
		"l_trig": true, "r_trig": true}), 0xFF, "all")


func test_flags() -> void:
	T.eq(InputReader.flags(true, false, false, true), 9, "focused + right")
	T.eq(InputReader.flags(true, true, true, true), 15, "all")
	T.eq(InputReader.flags(true, true, true, true, true), 31, "all + pointing at a menu panel")


func test_pose_ok() -> void:
	T.ok(InputReader.pose_ok(Vector3(0.1, 1.0, -0.3), Quaternion.IDENTITY), "finite")
	T.ok(not InputReader.pose_ok(Vector3(NAN, 1.0, 0.0), Quaternion.IDENTITY), "nan position")
	T.ok(not InputReader.pose_ok(Vector3.ZERO, Quaternion(INF, 0, 0, 1)), "inf rotation")


func test_press_edges() -> void:
	T.eq(InputReader.edges(0, 0x29), ["x", "b", "r_click"], "rising edges")
	T.eq(InputReader.edges(0x29, 0x29), [], "held is not a press")
	T.eq(InputReader.edges(0x29, 0x08), [], "release is not a press")


func test_fold_is_a_button_bit() -> void:
	T.eq(InputReader.pack_buttons({"fold": true}), 256, "bit 8, the menu's Fold now")


func test_hand_tracked_needs_high_confidence() -> void:
	T.ok(InputReader.hand_tracked(true, XRPose.XR_TRACKING_CONFIDENCE_HIGH), "optically tracked")
	T.ok(not InputReader.hand_tracked(true, XRPose.XR_TRACKING_CONFIDENCE_LOW), "IMU only: not tracked")
	T.ok(not InputReader.hand_tracked(false, XRPose.XR_TRACKING_CONFIDENCE_HIGH), "no data")


func test_save_and_discard_are_button_bits() -> void:
	T.eq(InputReader.pack_buttons({"save": true}), 512, "Save episode")
	T.eq(InputReader.pack_buttons({"discard": true}), 1024, "Discard episode")


func test_desktop_driver_never_runs_on_the_headset() -> void:
	# On the Quest the preview driver stayed alive (OpenXR not yet initialised in its _ready) and zeroed the sticks.
	T.ok(not DesktopDriver.should_run(true, false), "never on Android, even before OpenXR is up")
	T.ok(not DesktopDriver.should_run(false, true), "not with OpenXR running")
	T.ok(DesktopDriver.should_run(false, false), "the Mac preview")
	T.ok(not InputReader.desktop_allowed(true), "the input reader ignores desktop overrides on Android")


func test_gear_buttons_are_button_bits() -> void:
	T.eq(InputReader.pack_buttons({"gear1": true}), 2048, "menu: gear 1")
	T.eq(InputReader.pack_buttons({"gear2": true}), 4096, "menu: gear 2")
	T.eq(InputReader.pack_buttons({"gear3": true}), 8192, "menu: gear 3")
