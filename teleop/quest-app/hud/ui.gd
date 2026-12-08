## Mockup styling for the 2D HUD panels (Gerdoo look: dark glass, walnut amber, heart cyan).
class_name UI
extends RefCounted

const TEXT := Color("#E8EAEE")
const SOFT := Color("#C9CFD9")
const MUTED := Color("#A4ADBC")
const LABEL := Color("#8C95A5")
const AMBER := Color("#E0A458")
const CYAN := Color("#38D9FF")
const RED := Color("#FF5A5A")
const GLASS := Color(16 / 255.0, 20 / 255.0, 28 / 255.0, 0.88)
const EDGE := Color(1, 1, 1, 0.10)
const TONE := {"live": CYAN, "arms": AMBER, "rec": RED, "plain": TEXT, "muted": MUTED}


static func glass(radius := 18, border := EDGE) -> StyleBoxFlat:
	var s := StyleBoxFlat.new()
	s.bg_color = GLASS
	s.border_color = border
	s.set_border_width_all(2)
	s.set_corner_radius_all(radius)
	s.content_margin_left = 22
	s.content_margin_right = 22
	s.content_margin_top = 16
	s.content_margin_bottom = 16
	return s


static func label(text: String, size := 30, color := TEXT, bold := false) -> Label:
	var l := Label.new()
	l.text = text
	l.add_theme_font_size_override("font_size", size)
	l.add_theme_color_override("font_color", color)
	if bold:
		l.add_theme_constant_override("outline_size", 1)
		l.add_theme_color_override("font_outline_color", color)
	return l


## A wrapped paragraph: autowrap only works with a known width.
static func para(text: String, width: float, size := 22, color := MUTED) -> Label:
	var l := label(text, size, color)
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	l.custom_minimum_size = Vector2(width, 0)
	return l


static func caps(text: String) -> Label:
	return label(text.to_upper(), 24, LABEL, true)


static func card(border := EDGE) -> Array:
	var p := PanelContainer.new()
	p.add_theme_stylebox_override("panel", glass(18, border))
	var v := VBoxContainer.new()
	v.add_theme_constant_override("separation", 8)
	p.add_child(v)
	return [p, v]
