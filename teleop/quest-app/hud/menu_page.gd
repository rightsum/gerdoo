## Renders a menu page teleopd describes (the web panel's slow controls, spec 6.8): buttons, sliders, toggles,
## text lines. Each control calls on_act(item_id, value); buttons send their option index.
class_name MenuPage
extends RefCounted


static func build(box: Container, page: Dictionary, on_act: Callable) -> void:
	if page.get("waiting", false):
		box.add_child(UI.para("Waiting for the robot's panel service…", 560, 22, UI.AMBER))
	for it in page.get("items", []):
		var id := int(it.id)
		match String(it.kind):
			"buttons":
				box.add_child(UI.label(it.label, 26, UI.SOFT))
				var flow := HFlowContainer.new()
				flow.set_meta("item_id", id)
				var opts: Array = it.get("options", [])
				for i in opts.size():
					var b := Button.new()
					b.text = String(opts[i])
					b.toggle_mode = true
					b.button_pressed = int(it.value) == i
					var idx := i
					b.pressed.connect(func():
						for c in flow.get_children():
							c.button_pressed = c == b
						on_act.call(id, float(idx)))
					flow.add_child(b)
				box.add_child(flow)
			"slider":
				var row := HBoxContainer.new()
				var l := UI.label(it.label, 26, UI.SOFT)
				l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
				var val := UI.label(str(int(it.value)), 26)
				row.add_child(l)
				row.add_child(val)
				box.add_child(row)
				var s := HSlider.new()
				s.min_value = float(it.get("min", 0))
				s.max_value = float(it.get("max", 100))
				s.step = float(it.get("step", 1))
				s.value = float(it.value)
				s.custom_minimum_size = Vector2(0, 36)
				s.set_meta("item_id", id)
				s.value_changed.connect(func(x):
					val.text = str(int(x))
					on_act.call(id, x))
				box.add_child(s)
			"toggle":
				var t := CheckButton.new()
				t.text = it.label
				t.button_pressed = int(it.value) != 0
				t.set_meta("item_id", id)
				t.toggled.connect(func(on): on_act.call(id, 1.0 if on else 0.0))
				box.add_child(t)
			_:
				var line := UI.para("%s: %s" % [it.label, str(it.get("value", ""))], 560, 24, UI.TEXT)
				line.set_meta("item_id", id)
				box.add_child(line)


## The control for an item (buttons: the Array of its buttons), or null.
static func find(box: Container, id: int):
	for c in box.get_children():
		if c.has_meta("item_id") and int(c.get_meta("item_id")) == id:
			return c.get_children() if c is HFlowContainer else c
	return null
