# SPDX-License-Identifier: GPL-3.0-or-later
@tool
extends EditorPlugin

var picker: EditorFileDialog
var confirm: ConfirmationDialog
var pending: PackedScene
var previous: Node
var host: Node
var source: String
var exporting := false
var es := TranslationServer.get_locale().begins_with("es")

func _enter_tree():
    picker = EditorFileDialog.new()
    add_child(picker)
    picker.file_selected.connect(_picked)
    confirm = ConfirmationDialog.new()
    add_child(confirm)
    confirm.confirmed.connect(_apply)
    add_tool_menu_item("D’Visual → Godot", _choose.bind(false))
    add_tool_menu_item("Godot → D’Visual (GLB)", _choose.bind(true))

func _exit_tree():
    for title in ["D’Visual → Godot", "Godot → D’Visual (GLB)"]:
        remove_tool_menu_item(title)
    picker.queue_free()
    confirm.queue_free()

func _choose(outbound: bool):
    exporting = outbound
    picker.file_mode = EditorFileDialog.FILE_MODE_SAVE_FILE if exporting else EditorFileDialog.FILE_MODE_OPEN_FILE
    picker.access = EditorFileDialog.ACCESS_FILESYSTEM if exporting else EditorFileDialog.ACCESS_RESOURCES
    picker.filters = PackedStringArray(["*.glb"]) if exporting else PackedStringArray(["*.tscn"])
    picker.popup_centered_ratio(0.65)

func _picked(path: String):
    host = EditorInterface.get_edited_scene_root()
    if not host is Node3D:
        push_error("Abre una escena 3D / Open a 3D scene")
        return
    if exporting:
        if FileAccess.file_exists(path) or path.get_extension().to_lower() != "glb":
            push_error("Elige un GLB nuevo / Choose a new GLB")
            return
        var doc := GLTFDocument.new()
        var state := GLTFState.new()
        if doc.append_from_scene(host, state) != OK or doc.write_to_filesystem(state,path) != OK:
            push_error("GLB export failed")
        return
    if path.get_file() != "DVisual.tscn" or path == host.scene_file_path:
        push_error("Selecciona DVisual.tscn en otra carpeta / Select a different DVisual.tscn")
        return
    source = path
    var base := path.get_base_dir()
    var file := FileAccess.open(base.path_join("package_manifest.json"),FileAccess.READ)
    if not file or file.get_length() > 8388608:
        push_error("Missing or oversized manifest")
        return
    var data = JSON.parse_string(file.get_as_text())
    if not data is Dictionary or data.get("target") != "Godot" or not data.get("files") is Dictionary or not data.files.has("DVisual.tscn"):
        push_error("Invalid DVisual manifest")
        return
    for key in data.files:
        if not key is String or key.contains("..") or key.contains(":") or key.contains("\\") or key.begins_with("/") or not data.files[key] is Dictionary:
            push_error("Invalid path")
            return
        var digest := FileAccess.get_sha256(base.path_join(key))
        if digest.is_empty() or digest != data.files[key].get("sha256"):
            push_error("Conflicto / Conflict: " + key)
            return
    pending = ResourceLoader.load(path,"PackedScene",ResourceLoader.CACHE_MODE_REPLACE)
    if pending == null:
        return
    previous = host.get_node_or_null("DVisualLink")
    if previous and not previous.has_meta("dv_package"):
        push_error("DVisualLink already exists")
        return
    var preview := pending.instantiate()
    if not preview is Node3D:
        if preview: preview.free()
        return
    var counts := "%s · %d nodes" % [base, preview.get_child_count()]
    preview.free()
    confirm.dialog_text = counts + "\n" + (("¿Reemplazar la instancia y sus cambios locales?" if es else "Replace instance and local edits?") if previous else ("¿Vincular la escena?" if es else "Link this scene?"))
    confirm.popup_centered()

func _apply():
    if not is_instance_valid(host) or host != EditorInterface.get_edited_scene_root() or previous != host.get_node_or_null("DVisualLink"):
        return
    var linked := pending.instantiate(PackedScene.GEN_EDIT_STATE_INSTANCE) as Node3D
    linked.name = "DVisualLink"
    linked.set_meta("dv_package",source)
    var undo := get_undo_redo()
    undo.create_action("DVisual Link",UndoRedo.MERGE_DISABLE,host)
    if previous:
        linked.transform = previous.transform
        undo.add_do_method(host,"remove_child",previous)
        undo.add_undo_reference(previous)
    undo.add_do_method(host,"add_child",linked)
    undo.add_do_property(linked,"owner",host)
    undo.add_do_reference(linked)
    undo.add_undo_method(host,"remove_child",linked)
    if previous:
        undo.add_undo_method(host,"add_child",previous)
        undo.add_undo_property(previous,"owner",host)
    undo.commit_action()
