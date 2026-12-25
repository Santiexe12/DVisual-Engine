extends RefCounted
## Read explicitly selected neutral exports. No arbitrary code / asset loading.
var data: Dictionary = {}
var registry: Dictionary = {}
var error := ""
func fail(reason: String) -> bool:
	error = reason
	data.clear()
	registry.clear()
	return false

func position_ok(v: Variant) -> bool:
	if not v is Array or v.size() != 3:
		return false
	for n in v:
		if not (n is float or n is int) or not is_finite(float(n)) or absf(float(n)) > 1e12:
			return false
	return true

func json_file(path: String) -> Variant:
	if not FileAccess.file_exists(path):
		return null
	var file := FileAccess.open(path, FileAccess.READ)
	if file == null or file.get_length() > 64 * 1024 * 1024:
		return null
	return JSON.parse_string(file.get_as_text())

func load_bundle(folder: String, allow_draft: bool = false) -> bool:
	data.clear()
	registry.clear()
	error = ""
	var m: Variant = json_file(folder.path_join("manifest.json"))
	if not m is Dictionary or m.get("schema") != "dvnav-map-manifest" or m.get("schema_version") != 1 or m.get("stage") != "ND3":
		return fail("Manifest incompatible")
	if m.get("mode") != "production" and not allow_draft:
		return fail("Borrador: requiere autorización explícita")
	var map_path := folder.path_join("map.json")
	if m.get("map") != "map.json" or FileAccess.get_sha256(map_path) != m.get("map_sha256"):
		return fail("Huella del mapa incorrecta")
	var hashes: Variant = m.get("files")
	if not hashes is Dictionary or hashes.size()>4096:
		return fail("Manifest de archivos inválido")
	for name in hashes:
		if not name is String or name.contains("..") or name.contains("\\") or name.contains(":") or name.begins_with("/"):
			return fail("Ruta no permitida")
		var path := folder.path_join(name)
		if not FileAccess.file_exists(path) or FileAccess.get_sha256(path)!=hashes[name]:
			return fail("Huella incorrecta: "+name)
	var d: Variant = json_file(map_path)
	if not d is Dictionary or d.get("schema") != "dvnav" or d.get("schema_version") != 1 or d.get("behavior_version", 1) != 1:
		return fail("Versión incompatible")
	if d.get("project_id") != m.get("project_id") or d.get("revision") != m.get("revision"):
		return fail("Revisión no coincide")
	if d.get("units") != "meter":
		return fail("Runtime métrico requiere calibración")
	var cs: Variant = d.get("coordinate_system")
	if not cs is Dictionary or cs.get("up") != "Y" or cs.get("plane") != "XZ" or cs.get("handedness") != "right":
		return fail("Sistema de coordenadas incompatible")
	var collections := ["surfaces","routes","zones","agents","profiles","population_groups","schedules","interactions","portals","events"]
	for key in collections:
		var rows: Variant = d.get(key, [])
		if not rows is Array or rows.size() > 100000:
			return fail("Colección inválida: " + key)
		for r in rows:
			if not r is Dictionary or not r.get("id") is String or r["id"].length() != 36 or registry.has(r["id"]):
				return fail("Identidad inválida")
			registry[r["id"]] = {"kind":key,"record":r}
	for r in d.get("routes", []):
		if not r.get("nodes") is Array or r["nodes"].size() < 2 or r.get("status") in ["disabled","archived"]:
			# Disabled routes are preserved but never execute.
			if r.get("status") in ["disabled","archived"]:
				continue
			return fail("Ruta sin nodos")
		var node_ids := {}
		for i in range(r["nodes"].size()):
			var n: Variant = r["nodes"][i]
			if not n is Dictionary or not position_ok(n.get("position")) or not ref(n.get("surface_id"),"surfaces") or n.get("route_node_index") != i or not n.get("id") is String or node_ids.has(n["id"]):
				return fail("Nodo inválido")
			node_ids[n["id"]] = true
		for seg in r.get("segments",[]):
			if not seg is Dictionary or not node_ids.has(seg.get("from")) or not node_ids.has(seg.get("to")) or (seg.get("portal_id") != null and not ref(seg["portal_id"],"portals")):
				return fail("Segmento inválido")
	for link in d.get("portals",[]):
		if link.get("needs_surface_assignment",false) and link.get("from_surface")==null:
			continue
		if not ref(link.get("from_surface"),"surfaces") or not ref(link.get("to_surface"),"surfaces") or not position_ok(link.get("start")) or not position_ok(link.get("end")):
			return fail("Portal inválido")
	for a in d.get("agents",[]):
		if not position_ok(a.get("position")) or not ref(a.get("surface_id"),"surfaces") or not ref(a.get("profile_id"),"profiles"):
			return fail("NPC inválido")
		for rid in a.get("route_ids",[]):
			if not ref(rid,"routes"):
				return fail("Ruta ausente")
		if a.get("schedule_id") != null and not ref(a["schedule_id"],"schedules"):
			return fail("Horario ausente")
	for s in d.get("schedules",[]):
		for e in s.get("entries",[]):
			var a: Variant = e.get("start")
			var b: Variant = e.get("end")
			var kinds := {"route":"routes","zone":"zones","interaction":"interactions"}
			if not (a is float or a is int) or not (b is float or b is int) or a < 0 or a >= 86400 or b < 0 or b > 86400 or a == b:
				return fail("Intervalo inválido")
			if e.get("target_type") != "idle" and not ref(e.get("target_id"),kinds.get(e.get("target_type"),"")):
				return fail("Objetivo ausente")
	data = d
	return true

func ref(id: Variant, kind: String) -> bool:
	return id is String and registry.has(id) and registry[id]["kind"] == kind

func record(id: Variant, kind: String) -> Dictionary:
	return registry[id]["record"] if ref(id,kind) else {}

func vec3(p: Array) -> Vector3:
	return Vector3(float(p[0]),float(p[1]),float(p[2]))

func vec2(p: Array, pixels_per_meter: float) -> Vector2:
	return Vector2(float(p[0]),float(p[2])) * pixels_per_meter
