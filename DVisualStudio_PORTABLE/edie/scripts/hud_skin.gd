extends RefCounted
## Apariencia opcional de un control. Conserva los colores del PNG o la tira del GIF.

const HUD_CONFIG := "res://hud_personalizado.json"

var texture: Texture2D
var _atlas: AtlasTexture
var _frame_size := Vector2.ZERO
var _columns := 1
var _frames := 1
var _fps := 12.0
var _elapsed := 0.0
var _frame := 0


static func load_set(world: String, targets: Array[String]) -> Dictionary:
	return load_sections(["todos", world], targets)


static func load_sections(sections: Array[String], targets: Array[String]) -> Dictionary:
	var skins := {}
	if not FileAccess.file_exists(HUD_CONFIG):
		return skins
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(HUD_CONFIG))
	if not parsed is Dictionary:
		return skins
	for key: String in sections:
		var section: Variant = parsed.get(key)
		if not section is Dictionary:
			continue
		var items: Variant = section.get("adornos")
		if not items is Array:
			continue
		for item: Variant in items:
			if not item is Dictionary:
				continue
			var target := str(item.get("destino", "hud"))
			if not targets.has(target):
				continue
			var path := str(item.get("imagen", ""))
			if path.is_empty() or not ResourceLoader.exists(path, "Texture2D"):
				continue
			var image := ResourceLoader.load(path, "Texture2D") as Texture2D
			if image == null:
				continue
			var skin := new()
			skin._set_texture(image, item.get("anim"))
			skins[target] = skin
	return skins


func _set_texture(image: Texture2D, animation: Variant) -> void:
	texture = image
	if not animation is Dictionary:
		return
	_columns = clampi(int(animation.get("columnas", 1)), 1, image.get_width())
	var rows := clampi(int(animation.get("filas", 1)), 1, image.get_height())
	_frames = clampi(int(animation.get("cuadros", _columns * rows)), 1, _columns * rows)
	_fps = clampf(float(animation.get("fps", 12.0)), 0.1, 60.0)
	_frame_size = Vector2(image.get_width() / float(_columns), image.get_height() / float(rows))
	_atlas = AtlasTexture.new()
	_atlas.atlas = image
	_atlas.filter_clip = true
	_atlas.region = Rect2(Vector2.ZERO, _frame_size)
	texture = _atlas


func advance(delta: float) -> void:
	if _frames <= 1:
		return
	_elapsed = fposmod(_elapsed + delta, _frames / _fps)
	var frame := mini(int(_elapsed * _fps), _frames - 1)
	if frame == _frame:
		return
	_frame = frame
	var row := floori(frame / float(_columns))
	var origin := Vector2(frame % _columns, row) * _frame_size
	_atlas.region = Rect2(origin, _frame_size)
