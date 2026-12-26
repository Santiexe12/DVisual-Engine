extends Node3D

const ROULETTE := preload("res://scripts/ruleta.gd")
const TEXTURES := "res://assets/mundo_test/"
const GULAG := "res://assets/modelos/gulag/"
const WORKSHOP := Vector3(-260, 0, 0)
const EVENTS := Vector3(260, 0, 0)
const ENTRANCE := Vector3(0, 0.2, 33)
const PALETTE := [Color("6b655a"), Color("444c4d"), Color("65514b")]

var _arena: Node3D
var _player: CharacterBody3D
var _round := 1
var _round_sign: Label3D
var _roulette: CanvasLayer
var _voice: AudioStreamPlayer
var _fallback_art: TextureRect
var _test_room := false
var _round_has_art_arg := false


func _ready() -> void:
	_arena = get_parent_node_3d()
	_player = _arena.get_node("Player")
	_player.connect("died", _leave_preview)
	_pad("TEXTURAS\nY HUD", Color("65d0b7"), Vector3(-5,0,30.8), _enter.bind(WORKSHOP))
	_pad("RONDAS\nY RULETA", Color("f18b79"), Vector3(5,0,30.8), _enter.bind(EVENTS))
	for method: Dictionary in Survival.get_method_list():
		if method["name"] == "announce":
			_round_has_art_arg = method["args"].size() >= 5


func _pad(label: String, color: Color, position: Vector3, action: Callable) -> void:
	_arena.call("_pad", label, color, position, action)


func _enter(center: Vector3) -> void:
	_enter_room.call_deferred(center)


func _enter_room(center: Vector3) -> void:
	if not is_instance_valid(_player) or _player.get("dead"):
		return
	var key := "Texturas" if center == WORKSHOP else "Eventos"
	if not has_node(NodePath(key)):
		_make_room(center, key)
	_test_room = true
	Survival.set("test_hud_preview", true)
	Survival.set_wave_label("PRUEBA DEL HUD" if center == WORKSHOP else "RONDA %02d" % _round)
	_player.global_position = center + Vector3(0,0.2,6.6)
	_player.velocity = Vector3.ZERO
	_player.rotation.y = 0


func _leave_preview() -> void:
	if not _test_room:
		return
	_test_room = false
	Survival.set("test_hud_preview", false)
	Survival.set_wave_label("")
	Survival.hide_event_timer()
	_clear_art()
	if is_instance_valid(_voice):
		_voice.stop()
	if is_instance_valid(_player) and not _player.get("dead"):
		_player.global_position = ENTRANCE
		_player.velocity = Vector3.ZERO


func _exit_tree() -> void:
	if is_instance_valid(Survival):
		Survival.set("test_hud_preview", false)
	_clear_art()


func _material(stem: String, alternative: String, color: Color) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.roughness = 0.88
	var texture := _texture(TEXTURES + stem, [".png",".webp",".jpg",".jpeg"])
	if texture == null and alternative != "":
		texture = _texture(GULAG + alternative, [".png",".webp"])
	mat.albedo_texture = texture
	mat.albedo_color = Color.WHITE if texture else color
	var normal := _texture(TEXTURES + stem + "-normal", [".png",".webp"])
	if normal:
		mat.normal_enabled = true
		mat.normal_texture = normal
	return mat


func _texture(stem: String, extensions: Array) -> Texture2D:
	for ext: String in extensions:
		if ResourceLoader.exists(stem + ext):
			var texture := load(stem + ext) as Texture2D
			if texture:
				return texture
	return null


func _block(room: Node3D, center: Vector3, size: Vector3, mat: Material) -> void:
	_arena.call("_box", center, size, mat, room)


func _make_room(center: Vector3, key: String) -> void:
	var room := Node3D.new()
	room.name = key
	add_child(room)
	var wall := _material("pared", "bone-wall-albedo", PALETTE[0])
	var floor_mat := _material("piso", "dry-earth", PALETTE[1])
	var ceiling := _material("techo", "worn-limestone", PALETTE[2])
	if key == "Eventos":
		wall = _material("eventos-pared", "", Color("2b202c"))
		floor_mat = _material("eventos-piso", "", Color("251e2a"))
		ceiling = _material("eventos-techo", "", Color("362734"))
	# Divide las superficies en tramos para ver la repetición y las juntas.
	for x in range(-1, 2):
		for z in range(-1, 2):
			var tile := center + Vector3(x*6,0,z*6)
			_block(room, tile + Vector3(0,-0.25,0), Vector3(6,0.5,6), floor_mat)
			_block(room, tile + Vector3(0,4.8,0), Vector3(6,0.4,6), ceiling)
	for i in range(-1, 2):
		for side in [-1, 1]:
			_block(room, center + Vector3(i*6,2.3,side*9), Vector3(6,4.6,0.4), wall)
			_block(room, center + Vector3(side*9,2.3,i*6), Vector3(0.4,4.6,6), wall)
	for side in [-1, 1]:
		var light := OmniLight3D.new()
		light.position = center + Vector3(side*4,3.2,-1)
		light.light_color = Color("fff2de") if key == "Texturas" else Color("f8a0a0")
		light.light_energy = 2.25
		light.omni_range = 12.0
		room.add_child(light)
	_pad("VOLVER", Color("a5bbde"), center + Vector3(6,0,6), _leave_preview)
	if key == "Texturas":
		_pad("DAÑO\n30", Color("ff7c68"), center + Vector3(-4,0,2), _arena.call.bind("_hurt"))
		_pad("CURAR\n+ MUNICIÓN", Color("76df9b"), center + Vector3(0,0,2), _arena.call.bind("_heal"))
		_pad("AVISO\nDEL HUD", Color("ebbd76"), center + Vector3(4,0,2), _announce.bind("INSPECCIÓN", "Prueba de tipografía y distribución", UiStyle.GOLD))
		_block(room, center + Vector3(-4,0.7,-4), Vector3(2.2,1.4,2.2), wall)
	else:
		_make_event_pads(center)


func _make_event_pads(center: Vector3) -> void:
	_pad("MOSTRAR\nRONDA", Color("ffca7b"), center + Vector3(-4,0,2), _show_round)
	_pad("GIRAR\nRULETA", Color("e58aff"), center + Vector3(0,0,2), _spin)
	_pad("TEMPORIZADOR", Color("69d4d1"), center + Vector3(4,0,2), _test_timer)
	_pad("RONDA −", Color("e1a878"), center + Vector3(-4,0,-2), _change_round.bind(-1))
	_pad("RONDA +", Color("e1a878"), center + Vector3(4,0,-2), _change_round.bind(1))
	_round_sign = _arena.call("_sign", "RONDA 01", center + Vector3(0,2.3,-2), 42)
	_pad("DOBLE\nBAJA", Color("ff936b"), center + Vector3(-4,0,-6), _effect.bind("DOBLE BAJA", "double-kill"))
	_pad("MUERTE\nINSTANTÁNEA", Color("ff936b"), center + Vector3(0,0,-6), _effect.bind("MUERTE INSTANTÁNEA", "instant-kill"))
	_pad("AVISO\nFINAL", Color("ff936b"), center + Vector3(4,0,-6), _effect.bind("«YO QUE TÚ… MIRARÍA ARRIBA»", "final-warning"))


func _change_round(step: int) -> void:
	_round = maxi(_round + step, 1)
	var caption := "RONDA %02d" % _round
	_round_sign.text = caption
	Survival.set_wave_label(caption)


func _show_round() -> void:
	var key := "round-%02d" % _round
	_announce("RONDA %02d" % _round, "Mundo Test", UiStyle.GOLD, key)
	_play_voice(key, "round")


func _announce(title: String, subtitle: String, color: Color, art_key := "") -> void:
	_clear_art()
	if _round_has_art_arg:
		Survival.call("announce", title, subtitle, color, 2.2, art_key)
		return
	Survival.call("announce", title, subtitle, color, 2.2)
	if art_key != "":
		var texture := _texture("res://assets/ui/rondas/" + art_key, [".tres", ".png", ".webp", ".svg"])
		var banner := Survival.get("_banner") as Control
		var title_label := Survival.get("_banner_title") as Label
		if texture and banner and title_label:
			_fallback_art = TextureRect.new()
			_fallback_art.texture = texture
			_fallback_art.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
			_fallback_art.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
			_fallback_art.custom_minimum_size.y = 78
			_fallback_art.mouse_filter = Control.MOUSE_FILTER_IGNORE
			banner.add_child(_fallback_art)
			banner.move_child(_fallback_art, 0)
			title_label.hide()


func _clear_art() -> void:
	if is_instance_valid(_fallback_art):
		_fallback_art.queue_free()
		_fallback_art = null
		var title := Survival.get("_banner_title") as Label
		if title:
			title.show()


func _spin() -> void:
	if not is_instance_valid(_roulette):
		_roulette = ROULETTE.new()
		add_child(_roulette)
		# El observador del HUD conecta los recursos antes del siguiente cuadro.
		await get_tree().process_frame
		await get_tree().process_frame
	if is_instance_valid(_roulette) and _test_room:
		_roulette.call("spin")


func _test_timer() -> void:
	_announce("EVENTO ACTIVO", "Prueba de la barra y su posición", UiStyle.JADE)
	Survival.show_event_timer("TEMPORIZADOR DE PRUEBA", 10.0, UiStyle.JADE)


func _effect(title: String, key: String) -> void:
	_announce(title, "Prueba de locución", UiStyle.BLOOD)
	_play_voice(key)
	if key == "instant-kill":
		Survival.show_event_timer(title, 5.0, UiStyle.BLOOD)


func _play_voice(key: String, fallback := "") -> void:
	for stem: String in [key, fallback]:
		if stem == "":
			continue
		for ext: String in [".ogg", ".wav", ".mp3"]:
			var path := "res://audio/voces/locutor/" + stem + ext
			if not ResourceLoader.exists(path):
				continue
			if not is_instance_valid(_voice):
				_voice = AudioStreamPlayer.new()
				_voice.bus = "Voices" if AudioServer.get_bus_index("Voices") >= 0 else "Master"
				_voice.pitch_scale = 0.94
				add_child(_voice)
			_voice.stream = load(path) as AudioStream
			_voice.play()
			return
