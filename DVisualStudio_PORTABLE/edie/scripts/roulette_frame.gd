extends Node
## Presentación de la ruleta. El script original conserva el giro y el resultado.
const HudSkin := preload("res://scripts/hud_skin.gd")
const REFERENCE := Vector2(1280, 720)
const PLACEMENT_PREFIX := "ruleta.enfoque."
const SLOTS := {
	"roulette_frame": [Vector2.ZERO, 194.0, 2],
	"roulette_disk": [Vector2.ZERO, 172.0, 1],
	"roulette_hub": [Vector2.ZERO, 32.0, 3],
	"roulette_pointer": [Vector2(0, -90), 27.0, 4],
	"roulette_left": [Vector2(-144, 0), 82.0, 2],
	"roulette_right": [Vector2(144, 0), 82.0, 2],
	"roulette_spin": [Vector2(0, 102), 55.0, 2],
	"roulette_result": [Vector2(0, 102), 55.0, 2],
}
const BLUR_SHADER := """
shader_type canvas_item;
render_mode unshaded;
uniform sampler2D screen_texture : hint_screen_texture, repeat_disable, filter_linear;
uniform float blur_amount = 2.5;
uniform float shade = 0.38;
uniform float strength = 0.0;
void fragment() {
	vec2 step_uv = SCREEN_PIXEL_SIZE * (2.5 * blur_amount * strength);
	vec3 background = texture(screen_texture, SCREEN_UV).rgb * 4.0;
	for (int x = -1; x <= 1; x++) {
		for (int y = -1; y <= 1; y++) {
			if (x == 0 && y == 0) { continue; }
			float weight = (x == 0 || y == 0) ? 2.0 : 1.0;
			background += texture(screen_texture, SCREEN_UV + vec2(float(x), float(y)) * step_uv).rgb * weight;
		}
	}
	background /= 16.0;
	COLOR = vec4(background * (1.0 - shade * strength), 1.0);
}
"""

var _roulette: CanvasLayer
var _root: Control
var _wheel: Control
var _backdrop: CanvasLayer
var _blur: ShaderMaterial
var _art: TextureRect
var _skins: Dictionary
var _sprites: Dictionary = {}
var _zoom := 1.45
var _amount := 0.0
var _base_transform: Transform2D
var _base_layer: int
var _sizes := {}
var _tween: Tween
var _active := false
var _owns_pause := false
var _tree: SceneTree
var _placements := {}
var _focus_nodes := {}
var _base_wheel_center: Vector2


func configure(roulette: CanvasLayer, root: Control, world: String, config: Dictionary) -> void:
	_roulette = roulette
	_root = root
	_wheel = roulette.get("_wheel") as Control
	for section in ["todos", world]:
		var layout: Dictionary = config.get(section, {}).get("distribucion", {})
		for id: String in layout:
			if id.begins_with(PLACEMENT_PREFIX):
				var slot := id.trim_prefix(PLACEMENT_PREFIX)
				var merged: Dictionary = _placements.get(slot, {})
				merged.merge(layout[id], true)
				_placements[slot] = merged
	var options: Dictionary = config.get("todos", {}).get("efecto_ruleta", {})
	for section in ["todos", world]:
		for item in config.get(section, {}).get("adornos", []):
			var id: String = item.get("destino", "")
			if SLOTS.has(id):
				_sizes[id] = clampf(float(item.get("escala", 1.0)), 0.01, 8.0)
	_zoom = clampf(float(options.get("zoom", 1.45)), 1.0, 2.0)
	var destinations: Array[String] = ["roulette_backdrop"]
	for id: String in SLOTS:
		destinations.append(id)
	_skins = HudSkin.load_set(world, destinations)
	_blur = ShaderMaterial.new()
	var shader := Shader.new()
	shader.code = BLUR_SHADER
	_blur.shader = shader
	_blur.set_shader_parameter("blur_amount", clampf(float(options.get("blur", 2.5)), 0.0, 5.0))
	_blur.set_shader_parameter("shade", clampf(float(options.get("shade", 0.38)), 0.0, 0.9))


func _ready() -> void:
	_tree = get_tree()
	_roulette.process_mode = Node.PROCESS_MODE_ALWAYS
	process_mode = Node.PROCESS_MODE_ALWAYS
	_backdrop = CanvasLayer.new()
	_backdrop.layer = _roulette.layer - 1
	add_child(_backdrop)
	_backdrop.hide()
	var grab := BackBufferCopy.new()
	grab.copy_mode = BackBufferCopy.COPY_MODE_VIEWPORT
	_backdrop.add_child(grab)
	var veil := ColorRect.new()
	veil.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	veil.mouse_filter = Control.MOUSE_FILTER_STOP
	veil.material = _blur
	_backdrop.add_child(veil)
	if _skins.has("roulette_backdrop"):
		_art = TextureRect.new()
		_art.texture = _skins["roulette_backdrop"].texture
		_art.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		_art.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_COVERED
		_art.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_art.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
		_backdrop.add_child(_art)
	for id: String in SLOTS:
		if not _skins.has(id):
			continue
		var slot: Array = SLOTS[id]
		var sprite := Sprite2D.new()
		sprite.texture = _skins[id].texture
		sprite.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
		sprite.position = slot[0]
		var longest := maxf(sprite.texture.get_width(), sprite.texture.get_height())
		sprite.scale = Vector2.ONE * (float(slot[1]) * float(_sizes.get(id, 1.0)) / longest)
		sprite.z_index = int(slot[2])
		_wheel.add_child(sprite)
		_sprites[id] = sprite
	if _sprites.has("roulette_disk"):
		_wheel.draw.connect(_align_disk)
	if _skins.has("roulette_disk") and not _skins.has("roulette_pointer"):
		var pointer := Polygon2D.new()
		pointer.polygon = PackedVector2Array([Vector2(0, -78), Vector2(-11, -102), Vector2(11, -102)])
		pointer.color = Color(1.0, 0.95, 0.8)
		pointer.z_index = 4
		_wheel.add_child(pointer)
	_roulette.connect("finished", _landed)
	_root.visibility_changed.connect(_sync)
	_roulette.get_viewport().size_changed.connect(_resize_focus)
	_sync()


func _resize_focus() -> void:
	if _active:
		_set_focus.call_deferred(_amount)


func _show_slot(id: String, shown: bool) -> void:
	if _sprites.has(id):
		_sprites[id].visible = shown


func _sync() -> void:
	if _root.is_visible_in_tree():
		if _active: return
		_active = true
		_base_transform = _roulette.transform
		_base_layer = _roulette.layer
		_roulette.layer = maxi(60, _base_layer)
		_backdrop.layer = _roulette.layer - 1
		_owns_pause = not _tree.paused
		_tree.paused = true
		_backdrop.show()
		_base_wheel_center = _wheel.global_position
		_capture_focus_nodes()
		_show_slot("roulette_spin", true)
		_show_slot("roulette_result", false)
		_transition(1.0, 0.27)
	else:
		if not _active: return
		_transition(0.0, 0.2)
		_tween.tween_callback(_finish)


func _transition(target: float, seconds: float) -> void:
	if _tween: _tween.kill()
	_tween = create_tween().set_pause_mode(Tween.TWEEN_PAUSE_PROCESS)
	_tween.tween_method(_set_focus, _amount, target, seconds).set_trans(Tween.TRANS_CUBIC).set_ease(Tween.EASE_OUT)


func _set_focus(amount: float) -> void:
	_amount = amount
	_blur.set_shader_parameter("strength", amount)
	if _art: _art.modulate.a = amount * 0.8
	var factor := lerpf(1.0, _zoom, amount)
	var pivot := _base_transform * _base_wheel_center
	# El punto bajo la flecha conserva su alineación al escalar la capa.
	_roulette.transform = Transform2D(0.0, Vector2.ONE * factor, 0.0, pivot * (1.0 - factor)) * _base_transform
	_apply_placements(amount)


func _capture_focus_nodes() -> void:
	_focus_nodes.clear()
	var parts := {}
	for id: String in _sprites:
		parts[id.trim_prefix("roulette_")] = _sprites[id]
	parts["wheel"] = _wheel
	parts["title"] = _roulette.get("_title")
	parts["text"] = _roulette.get("_text")
	parts["backdrop"] = _art
	for slot: String in parts:
		var node: CanvasItem = parts[slot]
		if not node or not _placements.has(slot):
			continue
		var original := {"node": node, "position": node.position, "scale": node.scale,
			"layer": node.z_index, "relative": node.z_as_relative}
		if node is Control:
			original["size"] = node.size
		_focus_nodes[slot] = original


func _apply_placements(amount: float) -> void:
	var screen_scale := _roulette.get_viewport().get_visible_rect().size / REFERENCE
	if screen_scale.x <= 0 or screen_scale.y <= 0:
		return
	var inverse := _roulette.transform.affine_inverse()
	var layer_scale := _roulette.transform.get_scale()
	# The wheel goes first so assets with their own placement can cancel its transform.
	for slot: String in ["wheel"] + _focus_nodes.keys().filter(func(key): return key != "wheel"):
		if not _focus_nodes.has(slot):
			continue
		var original: Dictionary = _focus_nodes[slot]
		var node: CanvasItem = original["node"]
		var placement: Dictionary = _placements[slot]
		if placement.has("capa"):
			node.z_as_relative = false
			node.z_index = clampi(int(placement["capa"]), -4096, 4096)
		var values: Variant = placement.get("rect")
		if not values is Array or values.size() != 4:
			continue
		var rect := Rect2(Vector2(values[0], values[1]) * screen_scale,
			Vector2(values[2], values[3]) * screen_scale)
		if not rect.has_area() or not rect.position.is_finite() or not rect.size.is_finite():
			continue
		if slot == "backdrop":
			var art := node as TextureRect
			art.position = rect.position
			art.size = rect.size
		elif slot == "wheel":
			var desired_scale := rect.size / Vector2(172, 188) / layer_scale
			var parent_scale := _root.get_global_transform().get_scale()
			node.scale = (original["scale"] as Vector2).lerp(desired_scale / parent_scale, amount)
			var center := rect.position + rect.size * Vector2(0.5, 102.0 / 188.0)
			node.position = (original["position"] as Vector2).lerp(_root.get_global_transform().affine_inverse() * (inverse * center), amount)
		elif node is Sprite2D:
			var wheel_transform := _wheel.get_global_transform()
			var desired_position := wheel_transform.affine_inverse() * (inverse * rect.get_center())
			var texture_size := (node as Sprite2D).texture.get_size()
			var desired_scale := rect.size / texture_size / layer_scale / wheel_transform.get_scale()
			node.position = (original["position"] as Vector2).lerp(desired_position, amount)
			node.scale = (original["scale"] as Vector2).lerp(desired_scale, amount)
		else:
			var label := node as Control
			var root_transform := _root.get_global_transform()
			var desired_position := root_transform.affine_inverse() * (inverse * rect.position)
			var desired_size := rect.size / layer_scale / root_transform.get_scale()
			label.position = (original["position"] as Vector2).lerp(desired_position, amount)
			label.size = (original["size"] as Vector2).lerp(desired_size, amount)


func _restore_placements() -> void:
	for original: Dictionary in _focus_nodes.values():
		var node: CanvasItem = original["node"]
		node.position = original["position"]
		if node is Sprite2D or node == _wheel:
			node.scale = original["scale"]
		if node is Control:
			node.size = original["size"]
		node.z_index = original["layer"]
		node.z_as_relative = original["relative"]
	_focus_nodes.clear()



func _align_disk() -> void:
	var disk: Sprite2D = _sprites.get("roulette_disk")
	if disk:
		disk.rotation = float(_wheel.get("angle"))


func _landed(_entry: Dictionary) -> void:
	_align_disk()
	_show_slot("roulette_spin", false)
	_show_slot("roulette_result", true)


func _process(delta: float) -> void:
	if not _active: return
	for skin in _skins.values():
		skin.advance(delta)


func _finish() -> void:
	_active = false
	_roulette.transform = _base_transform
	_restore_placements()
	_roulette.layer = _base_layer
	_backdrop.hide()
	_release_pause()


func _release_pause() -> void:
	if _owns_pause and is_instance_valid(_tree):
		_tree.paused = false
	_owns_pause = false


func _exit_tree() -> void:
	_release_pause()
