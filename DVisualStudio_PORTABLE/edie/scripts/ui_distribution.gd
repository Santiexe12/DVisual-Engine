extends Node
## Coloca controles existentes sobre el lienzo de referencia, sin escalar su contenido.

const CONFIG := "res://hud_personalizado.json"
const REFERENCE := Vector2(1280, 720)

var _control: Control
var _rect: Rect2
var _queued := false


static func load_config() -> Dictionary:
	if not FileAccess.file_exists(CONFIG):
		return {}
	var config: Variant = JSON.parse_string(FileAccess.get_file_as_string(CONFIG))
	return config if config is Dictionary else {}


static func apply(config: Dictionary, sections: Array[String], targets: Dictionary) -> void:
	var layout := {}
	for key in sections:
		var section: Variant = config.get(key)
		if section is Dictionary and section.get("distribucion") is Dictionary:
			for id: String in section["distribucion"]:
				var values: Variant = section["distribucion"][id]
				if values is Dictionary:
					var item: Dictionary = layout.get(id, {})
					item.merge(values, true)
					layout[id] = item
	for id: String in targets:
		var item: Variant = layout.get(id)
		var control := targets[id] as Control
		if not item is Dictionary or control == null:
			continue
		if item.has("capa"):
			control.z_index = clampi(int(item["capa"]), RenderingServer.CANVAS_ITEM_Z_MIN,
				RenderingServer.CANVAS_ITEM_Z_MAX)
		var box: Variant = item.get("rect")
		if not box is Array or box.size() != 4:
			continue
		var rect := Rect2(float(box[0]), float(box[1]), float(box[2]), float(box[3]))
		if not rect.position.is_finite() or not rect.size.is_finite() or rect.size.x <= 0 or rect.size.y <= 0:
			continue
		var placement := new()
		placement._control = control
		placement._rect = rect
		placement._detach_from_container(control)
		control.add_child(placement)


func _detach_from_container(control: Control) -> void:
	var parent := control.get_parent()
	if parent is Container:
		var index := control.get_index()
		var slot := Control.new()
		slot.mouse_filter = Control.MOUSE_FILTER_IGNORE
		slot.custom_minimum_size = control.get_combined_minimum_size()
		slot.size_flags_horizontal = control.size_flags_horizontal
		slot.size_flags_vertical = control.size_flags_vertical
		slot.size_flags_stretch_ratio = control.size_flags_stretch_ratio
		slot.visible = control.visible
		parent.add_child(slot)
		parent.move_child(slot, index)
		control.reparent(slot, false)
		control.visibility_changed.connect(_mirror_visibility.bind(slot))
		(parent as Container).sort_children.connect(_schedule_layout)
	control.custom_minimum_size = Vector2.ZERO
	control.set_anchors_and_offsets_preset(Control.PRESET_TOP_LEFT)


func _mirror_visibility(slot: Control) -> void:
	slot.visible = _control.visible


func _ready() -> void:
	get_viewport().size_changed.connect(_schedule_layout)
	var ancestor := _control.get_parent()
	while ancestor is CanvasItem:
		(ancestor as CanvasItem).item_rect_changed.connect(_schedule_layout)
		ancestor = ancestor.get_parent()
	_schedule_layout()


func _schedule_layout() -> void:
	if is_inside_tree() and not _queued:
		_queued = true
		_refresh.call_deferred()


func _refresh() -> void:
	_queued = false
	if not is_inside_tree():
		return
	var factor := get_viewport().get_visible_rect().size / REFERENCE
	_control.set_size((_rect.size * factor).round(), true)
	var position := (_rect.position * factor).round()
	var parent := _control.get_parent() as CanvasItem
	if parent != null:
		position = parent.get_global_transform().affine_inverse() * position
	_control.set_position(position, true)
