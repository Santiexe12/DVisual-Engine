"""Instala el observador sin sustituir las versiones de los scripts de juego."""
import os
import re
import tempfile
from pathlib import Path


def write(path, content):
    if path.exists() and path.read_bytes() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(content)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def install(game):
    sources = Path(__file__).resolve().parents[1] / "scripts"
    project = game / "project.godot"
    original = project.read_bytes()
    entry = b'ZombodiacHudLayout="*res://scripts/hud_observer.gd"'
    if re.search(rb"(?m)^ZombodiacHudLayout=", original) and entry not in original:
        raise ValueError("El proyecto ya usa el nombre ZombodiacHudLayout para otro complemento.")
    for name in ("hud_observer.gd","hud_typography.gd","hud_keys.gd","roulette_frame.gd","hud_skin.gd","ui_distribution.gd"):
        if not (game/"scripts"/name).exists():
            write(game/"scripts"/name,(sources/name).read_bytes())
    if entry not in original:
        newline = b"\r\n" if b"\r\n" in original else b"\n"
        header = re.search(rb"(?m)^\[autoload\][ \t]*\r?$", original)
        if header:
            updated = original[:header.end()].rstrip(b"\r") + newline + entry + original[header.end():]
        else:
            updated = original + newline + b"[autoload]" + newline + entry + newline
        write(project, updated)
    # Also covers fonts passed directly to CanvasItem.draw_string (touch HUD).
    style = game / "scripts/ui_style.gd"
    if style.is_file():
        source = style.read_text(encoding="utf-8-sig")
        for signature, large in (
            ("static func title_font() -> Font:", "true"),
            ("static func minimal_font(spacing := 6, weight := 300) -> Font:", "false"),
        ):
            hook = (
                '\n\tvar custom_font: Font = preload("res://scripts/hud_typography.gd").game_font(' + large + ')'
                "\n\tif custom_font != null:\n\t\treturn custom_font"
            )
            if hook not in source:
                source = source.replace(signature, signature + hook, 1)
        write(style, source.encode("utf-8"))
    touch = game / "scripts/touch_controls.gd"
    if not touch.is_file():
        return
    source = touch.read_text(encoding="utf-8-sig")
    if "func _layout_button_rect(" in source:
        return
    center = "func _button_center(button: Dictionary) -> Vector2:"
    radius = "func _button_radius(button: Dictionary) -> float:"
    if center not in source or radius not in source:
        return
    source = source.replace(center, center + """
	var box := _layout_button_rect(button)
	if box.has_area(): return box.get_center()""")
    source = source.replace(radius, radius + """
	var box := _layout_button_rect(button)
	if box.has_area(): return minf(box.size.x, box.size.y) * 0.5""")
    source += """
func _layout_button_rect(button: Dictionary) -> Rect2:
	var layout := get_node_or_null("/root/ZombodiacHudLayout")
	if layout:
		return layout.call("touch_rect", str(button["id"]), _size())
	return Rect2()
"""
    if "var aim_center :=" in source and "var center := _stick_origin" in source:
        source = source.replace("if pos.x < _size().x * 0.45 and _stick_touch == -1:",
            'var move_box := _stick_box("move")\n\tvar aim_box := _stick_box("aim")\n\tvar move_hit := move_box.has_point(pos) if move_box.has_area() else pos.x < _size().x * 0.45\n\tif move_hit and _stick_touch == -1:')
        source = source.replace("_stick_origin = pos\n", "_stick_origin = move_box.get_center() if move_box.has_area() else pos\n")
        source = source.replace("if _aim_touch == -1:\n", "if _aim_touch == -1 and (not aim_box.has_area() or aim_box.has_point(pos)):\n", 1)
        source = source.replace("_aim_origin = pos\n", "_aim_origin = aim_box.get_center() if aim_box.has_area() else pos\n")
        for function, kind in (("_update_aim_stick","aim"), ("_update_stick","move")):
            start = source.index("func " + function + "()")
            end = source.index("\nfunc ",start+1)
            part = source[start:end].replace("STICK_RADIUS * Settings.touch_scale",f'_stick_radius("{kind}")')
            part = part.replace("if pull.length() > radius:", f'if pull.length() > radius and not _stick_box("{kind}").has_area():')
            source = source[:start] + part + source[end:]
        source = source.replace("var radius := STICK_RADIUS * ui_scale", 'var radius := _stick_radius("move")')
        source = source.replace("var offset := (_stick_position", 'if _stick_box("move").has_area(): center = _stick_box("move").get_center()\n\tvar offset := (_stick_position')
        source = source.replace("var aim_active := ", 'radius = _stick_radius("aim")\n\t\tvar aim_active := ')
        source = source.replace("var aim_offset := ", 'if _stick_box("aim").has_area(): aim_center = _stick_box("aim").get_center()\n\t\tvar aim_offset := ')
        source += """
func _stick_box(kind: String) -> Rect2:
	return _layout_button_rect({"id":kind})

func _stick_radius(kind: String) -> float:
	var box := _stick_box(kind)
	return maxf(1.0,minf(box.size.x,box.size.y)*0.5) if box.has_area() else STICK_RADIUS * Settings.touch_scale
"""
    if "func _in_hotbar(pos: Vector2) -> bool:" in source:
        source = source.replace("func _in_hotbar(pos: Vector2) -> bool:", """func _in_hotbar(pos: Vector2) -> bool:
	var observer := get_node_or_null("/root/ZombodiacHudLayout")
	if observer:
		var hit: int = observer.call("hotbar_hit",pos)
		if hit >= 0: return hit == 1""")
    write(touch, source.encode("utf-8"))
