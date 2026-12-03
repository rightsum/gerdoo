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
