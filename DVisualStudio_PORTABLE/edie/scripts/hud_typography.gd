extends RefCounted

const DISPLAY_PATH := "res://assets/fonts/zombodiac-tallada.ttf"
const BODY_PATH := "res://assets/fonts/texto.ttf"
static var _game_fonts: Dictionary = {}
var display: Font
var body: Font
const PULSE := """
shader_type canvas_item;
render_mode unshaded;

void fragment() {
	float line = sin(FRAGCOORD.x * 0.031 - TIME * 1.3) * 0.5 + 0.5;
	float highlight = smoothstep(0.65, 1.0, line);
	COLOR.rgb = mix(COLOR.rgb, min(COLOR.rgb * vec3(1.10, 1.04, 1.02), vec3(1.0)), highlight);
}
"""

var animated: bool
var _pulse: ShaderMaterial


func _init(use_animation: bool) -> void:
	if ResourceLoader.exists(DISPLAY_PATH) and ResourceLoader.exists(BODY_PATH):
		display = load(DISPLAY_PATH) as Font
		body = load(BODY_PATH) as Font
	animated = use_animation
	if animated:
		var shader := Shader.new()
		shader.code = PULSE
		_pulse = ShaderMaterial.new()
		_pulse.shader = shader


static func game_font(large: bool) -> Font:
	var observer := (Engine.get_main_loop() as SceneTree).root.get_node_or_null("ZombodiacHudLayout")
	if observer == null:
		return null
	var options: Variant = observer.get("config").get("todos", {}).get("tipografia", {})
	if not options is Dictionary or not options.get("activa", false):
		return null
	var path := DISPLAY_PATH if large else BODY_PATH
	if not _game_fonts.has(path) and ResourceLoader.exists(path):
		_game_fonts[path] = load(path) as Font
	return _game_fonts.get(path)


func apply(node: Node) -> void:
	if display == null or body == null:
		return
	if node is Label3D:
		(node as Label3D).font = body
	elif node is Label and (node as Label).label_settings:
		var label := node as Label
		var settings := label.label_settings.duplicate() as LabelSettings
		settings.font = display if settings.font_size >= 26 else body
		label.label_settings = settings
		_animate_label(label, settings.font_size)
	elif node is Label or node is Button:
		var control := node as Control
		var size := control.get_theme_font_size("font_size")
		control.add_theme_font_override("font", display if size >= 26 else body)
		if control is Label:
			_animate_label(control, size)
	elif node is RichTextLabel:
		var rich := node as RichTextLabel
		rich.add_theme_font_override("normal_font", body)
		rich.add_theme_font_override("bold_font", display)
		for style in ["italics_font", "bold_italics_font", "mono_font"]:
			rich.add_theme_font_override(style, body)
	elif node is LineEdit or node is TextEdit or node is ItemList or node is Tree or node is TabBar or node is TabContainer:
		(node as Control).add_theme_font_override("font", body)
	elif node is Window:
		var window := node as Window
		window.add_theme_font_override("title_font", body)
		if window is PopupMenu:
			window.add_theme_font_override("font", body)


func _animate_label(label: Label, size: int) -> void:
	if animated and size >= 26 and label.material == null and not label.use_parent_material:
		label.material = _pulse
