extends RefCounted
## Invoke explicitly from a trusted Godot 4 project. Never called by NPC Drawer.
## Static export of accessible meshes, collisions, navigation polygons and links.

static func _xyz(p: Vector3) -> Array:
	return [p.x, p.y, p.z]

static func _xz(p: Vector2, scale: float) -> Array:
	return [p.x * scale, 0.0, p.y * scale]

static func _meta(n: Node) -> Dictionary:
	return {"node_path": str(n.get_path()), "scene": n.scene_file_path, "groups": Array(n.get_groups()), "floor": str(n.get_meta("floor", ""))}

static func _faces3(n: Node3D, faces: PackedVector3Array, role: String) -> Dictionary:
	var vertices: Array = []
	var triangles: Array = []
	for i in range(faces.size()):
		vertices.append(_xyz(n.to_global(faces[i])))
	for i in range(0, faces.size(), 3):
		triangles.append([i, i+1, i+2])
	if n.global_transform.basis.determinant() < 0:
		for t in triangles:
			var tmp = t[1]
			t[1] = t[2]
			t[2] = tmp
	return {"key": str(n.get_path()) + ":" + role, "name": str(n.name), "role": role, "vertices": vertices, "triangles": triangles, "level": str(n.get_meta("floor", "")), "metadata": _meta(n)}

static func _poly2(n: Node2D, points: PackedVector2Array, role: String, scale: float) -> Dictionary:
	var vertices: Array = []
	var triangles: Array = []
	for p in points:
		vertices.append(_xz(n.to_global(p), scale))
	var ix = Geometry2D.triangulate_polygon(points)
	for i in range(0, ix.size(), 3):
		# XZ, +Y upward
		triangles.append([ix[i], ix[i+2], ix[i+1]])
	if n.global_transform.determinant() < 0:
		for t in triangles:
			var tmp = t[1]
			t[1] = t[2]
			t[2] = tmp
	return {"key": str(n.get_path()) + ":" + role, "name": str(n.name), "role": role, "vertices": vertices, "triangles": triangles, "level": str(n.get_meta("floor", "")), "metadata": _meta(n)}

static func export_map(root: Node, path: String, dimensions: int = 3, pixels_per_meter: float = 0.0) -> Error:
	if root == null or not root.is_inside_tree() or dimensions not in [2,3] or pixels_per_meter < 0:
		return ERR_INVALID_PARAMETER
	if FileAccess.file_exists(path):
		return ERR_ALREADY_EXISTS
	var scale: float = 1.0 / pixels_per_meter if pixels_per_meter > 0 else 1.0
	var output: Dictionary = {"schema":"dvmap","schema_version":1,"coordinate_system":{"handedness":"right","up":"Y","plane":"XZ"}, "units":"meter" if dimensions == 3 or pixels_per_meter > 0 else "map_unit", "layers": [], "links": [], "objects": [], "warnings": []}
	var stack: Array[Node] = [root]
	var count := 0
	while not stack.is_empty():
		var n: Node = stack.pop_back()
		count += 1
		if count > 100000:
			return ERR_OUT_OF_MEMORY
		for child in n.get_children():
			stack.push_back(child)
		if dimensions == 3 and n is Node3D:
			var spatial := n as Node3D
			output.objects.append({"metadata":_meta(n), "position":_xyz(spatial.global_position)})
			if n is MeshInstance3D and n.mesh != null:
				var faces: PackedVector3Array = n.mesh.get_faces()
				if faces.size() >= 3:
					output.layers.append(_faces3(spatial, faces, "visual"))
			elif n is CollisionShape3D and n.shape != null and not n.disabled:
				var faces: PackedVector3Array
				if n.shape is ConcavePolygonShape3D:
					faces = n.shape.get_faces()
				elif n.shape is BoxShape3D:
					var mesh := BoxMesh.new()
					mesh.size = n.shape.size
					faces = mesh.get_faces()
				else:
					output.warnings.append("CollisionShape3D omitida: " + str(n.get_path()) + " (" + n.shape.get_class() + ")")
				if faces.size() >= 3:
					output.layers.append(_faces3(spatial, faces, "collision"))
			elif n is NavigationRegion3D and n.navigation_mesh != null:
				var nm: NavigationMesh = n.navigation_mesh
				var vertices: Array = []
				for v in nm.vertices:
					vertices.append(_xyz(spatial.to_global(v)))
				var polys: Array = []
				for i in range(nm.get_polygon_count()):
					var poly := Array(nm.get_polygon(i))
					if spatial.global_transform.basis.determinant() < 0:
						poly.reverse()
					polys.append(poly)
				if not polys.is_empty():
					output.layers.append({"key":str(n.get_path())+":nav","name":str(n.name),"role":"navigation","vertices":vertices,"polygons":polys,"level":str(n.get_meta("floor","")),"metadata":_meta(n).merged({"enabled":n.enabled,"navigation_layers":n.navigation_layers})})
			elif n is NavigationLink3D:
				output.links.append({"name":str(n.name),"start":_xyz(spatial.to_global(n.start_position)),"end":_xyz(spatial.to_global(n.end_position)),"bidirectional":n.bidirectional,"enabled":n.enabled,"metadata":_meta(n)})
			elif n is CSGShape3D or n is MultiMeshInstance3D or n is GridMap:
				output.warnings.append("Geometría procedural/instanciada no accesible: "+str(n.get_path()))
		elif dimensions == 2 and n is Node2D:
			var spatial := n as Node2D
			output.objects.append({"metadata":_meta(n),"position":_xz(spatial.global_position,scale)})
			if n is Polygon2D:
				output.layers.append(_poly2(spatial,n.polygon,"visual",scale))
			elif n is CollisionPolygon2D and not n.disabled:
				if n.build_mode == CollisionPolygon2D.BUILD_SOLIDS:
					output.layers.append(_poly2(spatial,n.polygon,"collision",scale))
				else:
					output.warnings.append("CollisionPolygon2D segmentos sin superficie: "+str(n.get_path()))
			elif n is CollisionShape2D and n.shape != null and not n.disabled:
				var polygon: PackedVector2Array
				if n.shape is RectangleShape2D:
					var s: Vector2 = n.shape.size / 2.0
					polygon = PackedVector2Array([Vector2(-s.x,-s.y),Vector2(s.x,-s.y),Vector2(s.x,s.y),Vector2(-s.x,s.y)])
				elif n.shape is ConvexPolygonShape2D:
					polygon = n.shape.points
				else:
					output.warnings.append("CollisionShape2D omitida: "+str(n.get_path()))
				if polygon.size() >= 3:
					output.layers.append(_poly2(spatial,polygon,"collision",scale))
			elif n is NavigationRegion2D and n.navigation_polygon != null:
				var npoly: NavigationPolygon = n.navigation_polygon
				var vertices: Array = []
				for v in npoly.get_vertices():
					vertices.append(_xz(spatial.to_global(v),scale))
				var polys: Array = []
				for i in range(npoly.get_polygon_count()):
					polys.append(Array(npoly.get_polygon(i)))
				if not polys.is_empty():
					output.layers.append({"key":str(n.get_path())+":nav","name":str(n.name),"role":"navigation","vertices":vertices,"polygons":polys,"metadata":_meta(n).merged({"enabled":n.enabled,"navigation_layers":n.navigation_layers})})
			elif n is NavigationLink2D:
				output.links.append({"name":str(n.name),"start":_xz(spatial.to_global(n.start_position),scale),"end":_xz(spatial.to_global(n.end_position),scale),"bidirectional":n.bidirectional,"enabled":n.enabled,"metadata":_meta(n)})
			elif n is TileMap or n is Sprite2D:
				output.warnings.append("TileMap/Sprite requiere exportación raster/Tiled neutral: "+str(n.get_path()))
	if output.layers.is_empty():
		return ERR_DOES_NOT_EXIST
	# Output selected by user, never overwrite existing file.
	var file := FileAccess.open(path,FileAccess.WRITE)
	if file == null:
		return FileAccess.get_open_error()
	file.store_string(JSON.stringify(output))
	file.close()
	return OK
