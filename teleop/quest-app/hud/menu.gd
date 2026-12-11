## The left-side menu (mockup board 4): Y opens it; point with the right controller and pull the trigger.
## Arms, Neck & camera and Drive are live; the other sections arrive with later steps.
class_name Menu
extends Node

const SECTIONS := ["Arms", "Neck & camera", "Drive", "Recording", "Face & mood", "Lights", "Reactor screen", "Voice",
	"Audio", "Battery"]

@export var link: RobotLink
@export var input: InputReader
@export var hud: Hud
@export var pointer: Pointer

var settings := Settings.new()
var panel: HudPanel
var _section := "Arms"
var _task_buttons: Array[Button] = []
var _acted_at := -100.0
const PROXIED := ["Face & mood", "Lights", "Reactor screen", "Voice", "Audio"]
var _content: VBoxContainer
var _tabs := {}
var _since_send := 0.0


func _ready() -> void:
	panel = HudPanel.new(0.95, 0.95)
	panel.transform = HudPanel.placement(28.0, -2.0, 1.6)
	panel.visible = false
	if hud:
		hud.add_child(panel)
	if pointer:
		pointer.panels.append(panel)
	if input:
		input.pressed.connect(func(b): if b == "y": toggle())
	if link:
		link.menu_received.connect(_on_menu)
	var theme := Theme.new()
	theme.default_font_size = 28
	panel.root.theme = theme
	var bg := PanelContainer.new()
	bg.add_theme_stylebox_override("panel", UI.glass(24, Color(1, 1, 1, 0.14)))
	panel.fill(bg)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 16)
	bg.add_child(v)
	var head := HBoxContainer.new()
	var title := UI.label("Menu", 44, UI.TEXT, true)
	title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	head.add_child(title)
	head.add_child(UI.label("Point + trigger · Y to close", 22, UI.MUTED))
	v.add_child(head)
	var body := HBoxContainer.new()
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 20)
	v.add_child(body)
	var tabs := VBoxContainer.new()
	tabs.custom_minimum_size = Vector2(230, 0)
	for s in SECTIONS:
		var b := Button.new()
		b.text = s
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		b.toggle_mode = true
		b.pressed.connect(func(): show_section(s))
		tabs.add_child(b)
		_tabs[s] = b
	body.add_child(tabs)
	_content = VBoxContainer.new()
	_content.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_content.add_theme_constant_override("separation", 14)
	body.add_child(_content)
	show_section("Arms")


func _proxied_page(name: String) -> void:
	var page: Dictionary = link.menu_pages.get(name, {}) if link else {}
	if page.is_empty():
		_content.add_child(UI.para("Waiting for the robot (teleopd sends this page).", 560, 24))
		return
	MenuPage.build(_content, page, func(item: int, value: float):
		_acted_at = Time.get_ticks_msec() / 1000.0
		link.send_action(name, item, value))


## A newer copy of the open page redraws it, except right after the operator touched it (no slider jumps).
func _on_menu(m: Dictionary) -> void:
	if panel.visible and m.page == _section and Time.get_ticks_msec() / 1000.0 - _acted_at > 1.5:
		show_section(_section)


func task_buttons() -> Array[Button]:
	return _task_buttons


func _recording_page() -> void:
	var st: Dictionary = link.last_state if link else {}
	var t: Dictionary = link.last_tasks if link else {}
	_content.add_child(UI.label("Dataset %s · %d episodes" % [t.get("dataset", "?"), int(st.get("rec_saved", 0))], 26,
		UI.SOFT))
	_content.add_child(UI.para("B starts and stops an episode; then Save or Discard. Task:", 560, 24))
	_task_buttons.clear()
	var tasks: Array = t.get("tasks", [])
	for i in tasks.size():
		var b := Button.new()
		b.text = tasks[i]
		b.toggle_mode = true
		b.button_pressed = int(round(settings.values[Settings.TASK])) == i
		b.alignment = HORIZONTAL_ALIGNMENT_LEFT
		var idx := i
		b.pressed.connect(func():
			settings.set_value(Settings.TASK, idx)
			for k in _task_buttons.size():
				_task_buttons[k].button_pressed = k == idx
			_since_send = 99.0)
		_content.add_child(b)
		_task_buttons.append(b)
	if tasks.is_empty():
		_content.add_child(UI.para("No task list yet (teleopd sends it while recording is on).", 560, 24))
	_content.add_child(UI.para("Edit the tasks on the robot: ~/.config/gerdoo/tasks.txt, one per line.", 560, 22,
		UI.MUTED))


func toggle() -> void:
	panel.visible = not panel.visible


func _slider(text: String, key: int, lo: float, hi: float, step: float, fmt: String, scale := 1.0) -> void:
	var row := HBoxContainer.new()
	var l := UI.label(text, 26, UI.SOFT)
	l.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var val := UI.label(fmt % (settings.values[key] * scale), 26)
	row.add_child(l)
	row.add_child(val)
	_content.add_child(row)
	var s := HSlider.new()
	s.min_value = lo
	s.max_value = hi
	s.step = step
	s.value = settings.values[key]
	s.custom_minimum_size = Vector2(0, 36)
	s.value_changed.connect(func(x):
		settings.set_value(key, x)
		val.text = fmt % (settings.values[key] * scale)
		_since_send = 99.0)
	_content.add_child(s)


func _button(text: String, cb: Callable, danger := false) -> void:
	var b := Button.new()
	b.text = text
	if danger:
		b.add_theme_color_override("font_color", UI.RED)
	b.pressed.connect(cb)
	_content.add_child(b)


func show_section(s: String) -> void:
	_section = s
	for k in _tabs:
		_tabs[k].button_pressed = k == s
	for c in _content.get_children():
		c.queue_free()
	_content.add_child(UI.label(s, 34, UI.TEXT, true))
	match s:
		"Arms":
			_slider("Strength (torque limit)", Settings.STRENGTH, 0.3, 1.0, 0.05, "%d%%", 100.0)
			_slider("Max joint speed", Settings.MAX_JOINT_SPEED, 30, 270, 10, "%d°/s")
			_slider("Hand-to-gripper scale", Settings.ARM_SCALE, 0.5, 1.5, 0.05, "%.2f×")
			_slider("Grip force cap", Settings.GRIP_FORCE_CAP, 0.1, 1.0, 0.05, "%d%%", 100.0)
			_button("Fold now", func(): input.inject("fold"))
			_content.add_child(UI.para("Calibration and joint limits stay in the web panel for now.", 560))
		"Neck & camera":
			_button("Neck follows head: on / off (A)", func(): input.inject("a"))
			_button("Recentre the view (right stick press)", func(): input.inject("r_click"))
		"Drive":
			var row := HBoxContainer.new()
			for i in 3:
				var b := Button.new()
				b.text = ["Off", "Warn", "Warn + slow"][i]
				b.toggle_mode = true
				b.button_pressed = int(settings.values[Settings.DRIVE_ASSIST]) == i
				b.pressed.connect(func():
					settings.set_value(Settings.DRIVE_ASSIST, i)
					_since_send = 99.0
					show_section("Drive"))
				row.add_child(b)
			_content.add_child(UI.label("Drive assist", 26, UI.SOFT))
			_content.add_child(row)
			_content.add_child(UI.label("Gear (right squeeze click: 1 › 2 › 3 › 1)", 26, UI.SOFT))
			var gears := HBoxContainer.new()
			var now := HudModel.gear(link.last_state) if link else 0
			for g in [1, 2, 3]:
				var gb := Button.new()
				gb.text = ["1 · slow", "2 · medium", "3 · fast"][g - 1]   # speeds: teleopd's GEARS (the drive card's cap)
				gb.toggle_mode = true
				gb.button_pressed = now == g
				gb.pressed.connect(func():
					if input:
						input.inject("gear%d" % g)
					for k in gears.get_child_count():
						gears.get_child(k).button_pressed = k == g - 1)
				gears.add_child(gb)
			_content.add_child(gears)
			_content.add_child(UI.para("Every session starts in gear 1. The stop line moves out with speed: 15 cm "
				+ "creeping, about 28 cm at full speed in gear 3. It is always on.", 560))
		"Recording":
			_recording_page()
		"Face & mood", "Lights", "Reactor screen", "Voice", "Audio":
			_proxied_page(s)
		"Battery":
			var st: Dictionary = link.last_state
			var pct: int = st.get("battery_pct", 255)
			_content.add_child(UI.label("Motor pack: " + ("unknown" if pct == 255 else "%d%%" % pct), 30))
			_proxied_page("Battery")
		_:
			_content.add_child(UI.para("Coming in a later step.", 560, 26))


func _process(delta: float) -> void:
	_since_send += delta
	if link and link.connected and not settings.acked(int(link.last_state.get("settings_rev", -1))) and _since_send >= 1.0:
		_since_send = 0.0
		link.send_settings(settings.rev, settings.packet_values())
