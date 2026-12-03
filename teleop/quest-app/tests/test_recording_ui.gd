extends RefCounted


func _link(state: Dictionary, tasks := {}) -> RobotLink:
	var l := RobotLink.new()
	l.last_state = state
	l.last_tasks = tasks
	return l


func test_save_panel_only_while_an_episode_waits() -> void:
	var input := InputReader.new()
	var p := RecPanel.new()
	p.link = _link({"rec_state": 2, "rec_seconds": 12.0})
	p.input = input
	p._ready()
	p._process(0.0)
	T.ok(p.panel.visible, "visible while pending")
	p.save_button.pressed.emit()
	T.eq(input._inject, 512, "Save sends the save bit")
	p.link.last_state = {"rec_state": 1}
	p._process(0.0)
	T.ok(not p.panel.visible, "hidden while recording")
	p.discard_button.pressed.emit()
	T.eq(input._inject & 1024, 1024, "Discard sends the discard bit")
	p.panel.free()
	p.free()
	input.free()


func test_recording_page_lists_tasks_and_picks_one() -> void:
	var m := Menu.new()
	m.link = _link({"rec_saved": 12, "rec_task": 0}, {"dataset": "gerdoo-robot",
		"tasks": ["pick up the cube", "open the drawer"]})
	m._ready()
	m.show_section("Recording")
	var rows := m.task_buttons()
	T.eq(rows.size(), 2, "one row per task")
	rows[1].pressed.emit()
	T.near(m.settings.values[Settings.TASK], 1.0, 1e-9, "picking a task sets setting 7")
	m.panel.free()
	m.free()


func test_proxied_page_renders_and_acts() -> void:
	var page := GProto.unpack_menu(FileAccess.get_file_as_bytes(ProjectSettings.globalize_path("res://") +
		"/../fixtures/menu.bin"), FileAccess.get_file_as_string(ProjectSettings.globalize_path("res://") +
		"/../fixtures/key.hex").strip_edges().hex_decode())
	var box := VBoxContainer.new()
	(Engine.get_main_loop() as SceneTree).root.add_child(box)   # sliders only signal inside the tree
	var acts := []
	MenuPage.build(box, page, func(item: int, value: float): acts.append([item, value]))
	var toggle: CheckButton = MenuPage.find(box, 1)
	var slider: HSlider = MenuPage.find(box, 2)
	var look: Array = MenuPage.find(box, 3)
	T.ok(toggle != null and not toggle.button_pressed, "toggle off")
	T.near(slider.value, 40.0, 1e-6, "slider at 40")
	T.eq(look.size(), 2, "two look buttons")
	T.ok(look[1].button_pressed, "the current look selected")
	toggle.button_pressed = true
	slider.value = 70.0
	look[0].pressed.emit()
	T.eq(acts, [[1, 1.0], [2, 70.0], [3, 0.0]], "each control sends its item and value")
	box.free()
