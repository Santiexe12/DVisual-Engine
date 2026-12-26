extends Node
## Cataloga controles de pantalla cuando aparecen y aplica la distribución del editor.
const CONFIG := "res://hud_personalizado.json"
const CATALOG := "res://.godot/zombodiac-hud.json"
const BASE := Vector2(1280,720)
const Typography := preload("res://scripts/hud_typography.gd")
var _typography: Typography
var _pending_text: Array[WeakRef] = []
const Known := preload("res://scripts/hud_keys.gd")
const REF := BASE
var fields := {}
var config := {}
var captured := {}
var pending := {}
var tracked := {}
var modified := {}
var world := ""
var changed := false
var elapsed := 0.0

func read_json(path: String, fallback: Variant) -> Variant:
	if FileAccess.file_exists(path):
		var value: Variant = JSON.parse_string(FileAccess.get_file_as_string(path))
		if typeof(value) == typeof(fallback):
			return value
	return fallback

func _ready() -> void:
	process_mode = Node.PROCESS_MODE_ALWAYS
	config = read_json(CONFIG, {})
	if not FileAccess.file_exists("res://scripts/hud.gd") or not "hud_personalizado.json" in FileAccess.get_file_as_string("res://scripts/hud.gd"):
		_build_art()
	var text_options: Dictionary = config.get("todos", {}).get("tipografia", {})
	if text_options.get("activa", false):
		_typography = Typography.new(text_options.get("animada", true))
	if OS.has_feature("editor"):
		captured = read_json(CATALOG, {})
	for id: String in Known.KEYS:
		var owner_name := id.get_slice(".",0)
		if not fields.has(owner_name):
			fields[owner_name] = []
		fields[owner_name].append(id)
	get_tree().node_added.connect(_added)
	for child in get_tree().root.find_children("*","",true,false):
		_added(child)
	world = current_world()

func current_world() -> String:
	var state := get_node_or_null("/root/GameState")
	return str(state.get("world")) if state else ""

func _added(node: Node) -> void:
	if _typography and (node is Control or node is Label3D or node is Window):
		_pending_text.append(weakref(node))
	if node is Control:
		pending[node.get_instance_id()] = weakref(node)

func matches(owner: Node, id: String, c: Control) -> bool:
	var prop := id.get_slice(".",1)
	var parent := prop.ends_with("^")
	prop = prop.trim_suffix("^")
	var field := prop.get_slice("[",0)
	var value: Variant = owner.get(field)
	if prop.contains("["):
		var index := prop.get_slice("[",1).trim_suffix("]").to_int()
		if not value is Array or value.size() <= index:
			return false
		value = value[index]
	return value is Node and is_instance_valid(value) and (value.get_parent() == c if parent else value == c)

func segment(n: Node) -> String:
	var name_text := str(n.name)
	if not name_text.begins_with("@"):
		return name_text
	var kind := n.get_class()
	var index := 0
	for sibling in n.get_parent().get_children():
		if sibling == n: break
		if sibling.get_class() == kind: index += 1
	return kind + str(index)

func identify(c: Control) -> String:
	var n: Node = c
	var pieces: PackedStringArray = []
	var fallback := ""
	while n != null and n != get_tree().root:
		var script := n.get_script() as Script
		if script and not script.resource_path.is_empty():
			var stem := script.resource_path.get_file().get_basename()
			for id: String in fields.get(stem, []):
				if matches(n,id,c): return id
			if fallback == "" and (not pieces.is_empty() or n is CanvasLayer):
				fallback = stem + "/" + "/".join(pieces)
		if n is Node3D and c.get_canvas_layer_node() == null: return ""
		pieces.insert(0,segment(n))
		n = n.get_parent()
	if fallback == "" and (c.get_canvas_layer_node() or get_tree().current_scene is Control):
		fallback = "/".join(pieces)
	return "node:" + fallback if fallback != "" else ""

func item_data(id: String) -> Dictionary:
	var item: Dictionary = config.get("todos",{}).get("distribucion",{}).get(id,{}).duplicate()
	item.merge(config.get(world,{}).get("distribucion",{}).get(id,{}),true)
	return item

const RouletteFrame := preload("res://scripts/roulette_frame.gd")

func register(c: Control) -> void:
	var id := identify(c)
	if id.is_empty(): return
	var key := c.get_instance_id()
	tracked[key] = [weakref(c),id]
	c.tree_exiting.connect(_forget.bind(key),CONNECT_ONE_SHOT)
	if OS.has_feature("editor") and not captured.has(id):
		var r := c.get_global_rect()
		var factor := BASE / c.get_viewport_rect().size.max(Vector2.ONE)
		var xy := r.position * factor
		var wh := r.size * factor
		var label := str(c.name) if not str(c.name).begins_with("@") else c.get_class()
		if c is Label or c is Button:
			var caption := str(c.get("text")).strip_edges().left(36)
			if caption != "": label = caption
		captured[id] = [label,[roundi(xy.x),roundi(xy.y),maxi(8,roundi(wh.x)),maxi(8,roundi(wh.y))]]
		changed = true
	if id == "ruleta._root" and c.get_parent() is CanvasLayer:
		var roulette := c.get_parent() as CanvasLayer
		var controller := RouletteFrame.new()
		controller.configure(roulette, c, world, config)
		roulette.add_child(controller)
	update_item(key)

func _forget(key: int) -> void:
	if modified.has(key) and tracked.has(key):
		var c: Control = tracked[key][0].get_ref()
		if c:
			for sig in watched_signals(c):
				if sig.is_connected(modified[key][5]):
					sig.disconnect(modified[key][5])
	tracked.erase(key)
	modified.erase(key)

func watched_signals(c: Control) -> Array[Signal]:
	var signals: Array[Signal] = [c.get_viewport().size_changed]
	if c.get_parent() is Container: signals.append(c.get_parent().sort_children)
	var parent := c.get_parent_control()
	if parent: signals.append(parent.item_rect_changed)
	return signals

func update_item(key: int) -> void:
	var c: Control = tracked[key][0].get_ref()
	if not c: return
	var id: String = tracked[key][1]
	var item := item_data(id)
	if item.is_empty() and not modified.has(key): return
	if not modified.has(key):
		var offsets := []
		var anchors := []
		for edge in 4:
			offsets.append(c.get_offset(edge))
			anchors.append(c.get_anchor(edge))
		var callback := func(): _schedule(key)
		modified[key] = [anchors,offsets,c.custom_minimum_size,c.scale,c.z_index,callback]
		for sig in watched_signals(c):
			sig.connect(callback)
	var old: Array = modified[key]
	c.z_index = clampi(int(item.get("capa",old[4])),-4096,4096)
	var box: Variant = item.get("rect")
	if not box is Array or box.size() != 4:
		if c.has_meta("zombodiac_positioned"):
			c.remove_meta("zombodiac_positioned")
			c.custom_minimum_size = old[2]
			c.scale = old[3]
			for edge in 4:
				c.set_anchor(edge,old[0][edge],false)
				c.set_offset(edge,old[1][edge])
			if c.get_parent() is Container: c.get_parent().queue_sort()
		return
	var factor := c.get_viewport_rect().size / BASE
	var pos := Vector2(box[0],box[1]) * factor
	var dimensions := Vector2(box[2],box[3]) * factor
	if dimensions.x <= 0 or dimensions.y <= 0: return
	c.set_meta("zombodiac_positioned",true)
	# El dibujo de la rueda usa el origen como centro e incluye una flecha de 16 px.
	var parent := c.get_parent_control()
	var parent_scale := parent.get_global_transform().get_scale() if parent else Vector2.ONE
	if id == "ruleta._root":
		c.set_size(Vector2(600,360))
		c.scale = dimensions / Vector2(600,287) / parent_scale
		pos.y -= 73.0 * c.scale.y * parent_scale.y
	elif id == "ruleta._wheel":
		c.scale = dimensions / Vector2(172,188) / parent_scale
		pos += Vector2(86,102)*c.scale*parent_scale
	else:
		c.custom_minimum_size = Vector2.ZERO
		c.set_size(dimensions / parent_scale)
	c.global_position = pos

var queued := {}
func _schedule(key: int) -> void:
	if tracked.has(key) and not queued.has(key):
		queued[key] = true
		_refresh.call_deferred(key)

func _refresh(key: int) -> void:
	queued.erase(key)
	if tracked.has(key): update_item(key)

func _process(delta: float) -> void:
	for ref in _pending_text:
		var node := ref.get_ref() as Node
		if is_instance_valid(node) and node.is_inside_tree():
			_typography.apply(node)
	_pending_text.clear()
	if not pending.is_empty():
		var batch := pending
		pending = {}
		for ref: WeakRef in batch.values():
			var c := ref.get_ref() as Control
			if c and c.is_inside_tree(): register(c)
	elapsed += delta
	if elapsed < 0.35: return
	elapsed = 0.0
	var active := current_world()
	var reload_config := false
	if OS.has_feature("editor"):
		var updated: Dictionary = read_json(CONFIG,{})
		if updated != config:
			config = updated
			reload_config = true
	if world != active or reload_config:
		world = active
		for key: int in tracked.keys(): _schedule(key)
	flush_catalog()

func flush_catalog() -> void:
	if changed:
		var path := ProjectSettings.globalize_path(CATALOG)
		var file := FileAccess.open(path+".tmp",FileAccess.WRITE)
		if file:
			file.store_string(JSON.stringify(captured))
			file.close()
			changed = DirAccess.rename_absolute(path+".tmp",path) != OK

func _exit_tree() -> void:
	flush_catalog()

func touch_rect(id: String, viewport_size: Vector2) -> Rect2:
	var box: Variant = item_data("touch."+id).get("rect")
	if box is Array and box.size() == 4:
		var factor := viewport_size / BASE
		return Rect2(Vector2(box[0],box[1])*factor,Vector2(box[2],box[3])*factor)
	return Rect2()

func hotbar_hit(pos: Vector2) -> int:
	var custom := false
	for key: int in modified:
		if str(tracked[key][1]).begins_with("hotbar._panels") and item_data(tracked[key][1]).has("rect"):
			custom = true
			break
	if not custom: return -1
	for data: Array in tracked.values():
		var id: String = data[1]
		if id.begins_with("hotbar._panels[") and id.ends_with("]"):
			var c: Control = data[0].get_ref()
			if c and c.is_visible_in_tree() and c.get_global_rect().has_point(pos): return 1
	return 0

func _build_art() -> void:
	var layer := CanvasLayer.new()
	layer.layer = 2
	add_child(layer)
	var canvas := Node2D.new()
	layer.add_child(canvas)
	canvas.scale = get_viewport().get_visible_rect().size / REF
	get_viewport().size_changed.connect(func(): canvas.scale = get_viewport().get_visible_rect().size / REF)
	for item in config.get("todos",{}).get("adornos",[]):
		if not item is Dictionary or item.get("destino","hud") != "hud":
			continue
		var file := str(item.get("imagen",""))
		if not file.begins_with("res://hud/adornos/") or not ResourceLoader.exists(file):
			continue
		var image := load(file) as Texture2D
		if not image:
			continue
		var art := Sprite2D.new()
		art.texture = image
		art.centered = false
		var anchor = item.get("anchor",[0,0])
		var pos = item.get("pos",[0,0])
		art.position = Vector2(anchor[0],anchor[1])*REF + Vector2(pos[0],pos[1])
		art.scale = Vector2.ONE * clampf(float(item.get("escala",1)),0.01,8)
		art.z_index = clampi(int(item.get("capa",0)),-4096,4096)
		canvas.add_child(art)
		var anim = item.get("anim",{})
		if not anim.is_empty():
			art.hframes = clampi(int(anim.get("columnas",1)),1,256)
			art.vframes = clampi(int(anim.get("filas",1)),1,256)
			var count := clampi(int(anim.get("cuadros",1)),1,art.hframes*art.vframes)
			var fps := clampf(float(anim.get("fps",10)),1,60)
			var tween := art.create_tween().set_loops()
			tween.tween_property(art,"frame",count-1,count/fps).from(0)
