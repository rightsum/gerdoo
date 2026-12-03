## The code keypad for pairing (point + trigger), shown while the headset is not paired.
class_name Keypad
extends Node

signal submitted(code: String)

@export var hud: Node3D
@export var pointer: Pointer
@export var pairing: Pairing

var panel: HudPanel
var code := ""
var _title: Label
var _digits: Label


func _ready() -> void:
	panel = HudPanel.new(0.62, 0.8)
	panel.transform = HudPanel.placement(0.0, -4.0, 1.4)
	if hud:
		hud.add_child(panel)
	if pointer:
		pointer.panels.append(panel)
	var theme := Theme.new()
	theme.default_font_size = 36
	panel.root.theme = theme
	var bg := PanelContainer.new()
	bg.add_theme_stylebox_override("panel", UI.glass(24, Color(UI.CYAN, 0.5)))
	panel.fill(bg)
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 12)
	bg.add_child(v)
	_title = UI.para("Pair with Gerdoo", 560, 28, UI.TEXT)
	v.add_child(_title)
	_digits = UI.label("_ _ _ _ _ _", 56, UI.TEXT, true)
	_digits.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	v.add_child(_digits)
	var grid := GridContainer.new()
	grid.columns = 3
	grid.add_theme_constant_override("h_separation", 10)
	grid.add_theme_constant_override("v_separation", 10)
	for name in ["1", "2", "3", "4", "5", "6", "7", "8", "9", "del", "0", "ok"]:
		var b := Button.new()
		b.text = {"del": "⌫", "ok": "OK"}.get(name, name)
		b.custom_minimum_size = Vector2(170, 90)
		var n: String = name
		b.pressed.connect(func(): press(n))
		grid.add_child(b)
	v.add_child(grid)
	if pairing:
		pairing.changed.connect(_refresh)
		submitted.connect(func(c): pairing.submit_code(c))
	_refresh()


func press(name: String) -> void:
	if name == "del":
		code = code.substr(0, max(0, code.length() - 1))
	elif name == "ok":
		if code.length() == 6:
			submitted.emit(code)
			code = ""
	elif code.length() < 6:
		code += name
	_refresh()


func _refresh() -> void:
	var shown := ""
	for i in 6:
		shown += (code[i] if i < code.length() else "_") + (" " if i < 5 else "")
	_digits.text = shown
	if pairing:
		_title.text = pairing.message
		panel.visible = pairing.state in [Pairing.DISCOVERING, Pairing.CODE_ENTRY, Pairing.WAITING]
