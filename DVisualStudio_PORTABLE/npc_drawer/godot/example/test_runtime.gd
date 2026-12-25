extends SceneTree
const Loader = preload("res://addons/dvisual_npc/loader.gd")
const Controller = preload("res://addons/dvisual_npc/controller.gd")
const Exporter = preload("res://addons/dvisual_npc/map_export.gd")
var hits2 := 0
var hits3 := 0
var blocked_count := 0
var portal_count := 0
var failures := 0
func require(ok: bool, message: String):
	if not ok:
		push_error(message)
		failures += 1
	else:
		print("PASS ",message)

func _initialize():
	call_deferred("run")

func run():
	var loader := Loader.new()
	require(loader.load_bundle("res://bundle"), "validated production bundle load")
	if failures:
		quit(1)
		return
	var ids: Dictionary = JSON.parse_string(FileAccess.get_file_as_string("res://fixture_ids.json"))
	var scene := Node.new()
	root.add_child(scene)
	var region3 := NavigationRegion3D.new()
	var mesh := NavigationMesh.new()
	mesh.vertices = PackedVector3Array([Vector3(0,0,0),Vector3(0,0,12),Vector3(8,0,12),Vector3(8,0,0)])
	mesh.add_polygon(PackedInt32Array([0,1,2,3]))
	region3.navigation_mesh = mesh
	scene.add_child(region3)
	var region2 := NavigationRegion2D.new()
	var poly := NavigationPolygon.new()
	poly.vertices = PackedVector2Array([Vector2(0,0),Vector2(80,0),Vector2(80,120),Vector2(0,120)])
	poly.add_polygon(PackedInt32Array([0,1,2,3]))
	region2.navigation_polygon = poly
	scene.add_child(region2)
	var body3 := CharacterBody3D.new()
	body3.position = Vector3(2.5,0,5.5)
	scene.add_child(body3)
	var nav3 := NavigationAgent3D.new()
	nav3.path_desired_distance = 0.1
	nav3.target_desired_distance = 0.1
	body3.add_child(nav3)
	var body2 := CharacterBody2D.new()
	body2.position = Vector2(25,55)
	scene.add_child(body2)
	var nav2 := NavigationAgent2D.new()
	nav2.path_desired_distance = 1.0
	nav2.target_desired_distance = 1.0
	body2.add_child(nav2)
	var c3 := Controller.new()
	body3.add_child(c3)
	var c2 := Controller.new()
	body2.add_child(c2)
	c3.move_3d.connect(func(v): body3.velocity=v; body3.move_and_slide())
	c2.move_2d.connect(func(v): body2.velocity=v; body2.move_and_slide())
	c3.arrived.connect(func(_id): hits3+=1)
	c2.arrived.connect(func(_id): hits2+=1)
	c3.blocked.connect(func(_reason): blocked_count+=1)
	c3.portal_requested.connect(func(id,_destination): portal_count+=1; c3.confirm_portal(id))
	for i in range(5):
		await physics_frame
	require(NavigationServer3D.map_get_iteration_id(nav3.get_navigation_map())>0,"3D nav synchronized")
	require(NavigationServer2D.map_get_iteration_id(nav2.get_navigation_map())>0,"2D nav synchronized")
	require(c3.configure(loader,ids["agent"],body3,nav3),"3D controller configure")
	require(c2.configure(loader,ids["agent"],body2,nav2,10),"2D controller configure")
	for i in range(10):
		await physics_frame
	require(body3.position.distance_to(Vector3(2.5,0,5.5))<0.1 and body2.position.distance_to(Vector2(25,55))<1,"node wait before movement")
	for i in range(125):
		await physics_frame
	require(hits2>=2 and body2.position.x>43,"2D nav movement and arrival")
	require(hits3>=2 and body3.position.x>4.3,"3D nav movement and arrival")
	c3.set_portal(ids["portal"],false)
	c3.set_game_seconds(110)
	require(c3.route.get("id")==ids["route2"],"schedule route switch")
	for i in range(20):
		await physics_frame
	require(blocked_count>0 and body3.position.x<4.8,"closed portal blocks")
	c3.set_portal(ids["portal"],true)
	for i in range(100):
		await physics_frame
	require(portal_count>=1 and body3.position.x>6.3,"portal reopened and explicit game acknowledgement")
	var map_path := "user://test_nd3_map.dvmap"
	if FileAccess.file_exists(map_path):
		DirAccess.remove_absolute(map_path)
	require(Exporter.export_map(scene,map_path,3)==OK,"Godot trusted scene export")
	var map: Variant = JSON.parse_string(FileAccess.get_file_as_string(map_path))
	require(map is Dictionary and not map.get("layers",[]).is_empty(),"export includes actual navigation mesh")
	DirAccess.remove_absolute(map_path)
	print("Godot runtime failures=",failures)
	quit(1 if failures else 0)
