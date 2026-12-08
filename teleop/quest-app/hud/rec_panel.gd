## The pending episode's choice (phase 5): Save or Discard under the head view, point + trigger. Shown only while
## teleopd says an episode waits (rec_state 2); each button holds its bit for a few packets.
class_name RecPanel
extends Node

@export var link: RobotLink
@export var input: InputReader
@export var hud: Node3D
@export var pointer: Pointer

var panel: HudPanel
var save_button: Button
var discard_button: Button
var _title: Label


func _ready() -> void:
	panel = HudPanel.new(0.9, 0.2)
	panel.transform = HudPanel.placement(0.0, -37.0, 1.5)   # under the LiDAR strip and the hints
	panel.visible = false
	var theme := Theme.new()
	theme.default_font_size = 28
	panel.root.theme = theme
	if hud:
		hud.add_child(panel)
	if pointer:
		pointer.panels.append(panel)
	var bg := PanelContainer.new()
	bg.add_theme_stylebox_override("panel", UI.glass(24, Color(UI.RED, 0.6)))
	panel.fill(bg)
	var v := VBoxContainer.new()
	bg.add_child(v)
	_title = UI.label("Episode stopped", 30, UI.TEXT, true)
	v.add_child(_title)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 24)
	v.add_child(row)
	save_button = Button.new()
	save_button.text = "Save episode"
	save_button.custom_minimum_size = Vector2(300, 64)
	save_button.pressed.connect(func(): if input: input.inject("save"))
	row.add_child(save_button)
	discard_button = Button.new()
	discard_button.text = "Discard"
	discard_button.custom_minimum_size = Vector2(220, 64)
	discard_button.add_theme_color_override("font_color", UI.RED)
	discard_button.pressed.connect(func(): if input: input.inject("discard"))
	row.add_child(discard_button)


func _process(_delta: float) -> void:
	var s: Dictionary = link.last_state if link else {}
	panel.visible = int(s.get("rec_state", 0)) == 2
	if panel.visible:
		var tasks: Array = link.last_tasks.get("tasks", []) if link else []
		var i := int(s.get("rec_task", 0))
		var task: String = tasks[i] if i < tasks.size() else ""
		_title.text = "Episode stopped (%s)%s" % [HudModel.clock(s.get("rec_seconds", 0.0)),
			"" if task.is_empty() else " · " + task]
