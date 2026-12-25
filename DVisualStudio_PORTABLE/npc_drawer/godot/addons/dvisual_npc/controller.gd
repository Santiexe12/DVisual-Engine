extends Node
## Attach as a child/controller of a game NPC; only emits requested locomotion.
## The game owns CharacterBody movement, collision, actual portal traversal and actions.
signal move_3d(velocity: Vector3)
signal move_2d(velocity: Vector2)
signal arrived(node_id: String)
signal action_requested(action: String)
signal portal_requested(portal_id: String, destination: Vector3)
signal blocked(reason: String)
signal schedule_changed(route_id: String)
signal interaction_requested(interaction_id: String, action: String)
signal event_received(event_id: String, payload: Dictionary)
signal task_requested(kind: String, target_id: String)

var loader: RefCounted
var body: Node
var nav: Node
var route: Dictionary = {}
var agent: Dictionary = {}
var index := 0
var direction := 1
var previous_index := -1
var rng := RandomNumberGenerator.new()
var wait := 0.0
var ready_map := false
var target_set := false
var pixels_per_meter := 1.0
var preview_debug := false
var game_seconds := 0
var portal_overrides: Dictionary = {}
var portal_pending := ""
var finished := false
var blocked_reason := ""
var world_context: Dictionary = {}
var scheduled := false
var known_events: Dictionary = {}

func configure(source: RefCounted, agent_id: String, actor: Node, navigation_agent: Node, ppm: float = 1.0, debug_only: bool = false, seed_value: int = 0) -> bool:
	loader = source
	body = actor
	nav = navigation_agent
	pixels_per_meter = ppm
	preview_debug = debug_only
	rng.seed = seed_value
	agent = loader.record(agent_id,"agents")
	if agent.is_empty() or not is_instance_valid(body) or ppm <= 0:
		return false
	if not debug_only and not (body is Node3D and nav is NavigationAgent3D or body is Node2D and nav is NavigationAgent2D):
		return false
	if not agent.get("route_ids",[]).is_empty():
		return select_route(agent["route_ids"][0])
	return true

func select_route(id: String) -> bool:
	var r: Dictionary = loader.record(id,"routes")
	if r.is_empty() or r.get("status") in ["disabled","archived"] or r.get("nodes",[]).size() < 2:
		blocked.emit("Ruta inválida")
		return false
	# Branch/weighted/area tasks require a game adapter; no false linear fallback.
	if r.get("type") not in ["linear","loop","pingpong","stops","origin_destination","corridor","vehicle","boat","portal","cinematic","weighted_patrol","branched","wander"]:
		blocked.emit("Tipo de ruta requiere adaptador de juego: " + str(r.get("type")))
		return false
	route = r
	index = 0
	previous_index = -1
	direction = 1
	wait = 0
	finished = false
	target_set = false
	portal_pending = ""
	blocked_reason = ""
	schedule_changed.emit(id)
	return true

func stop_motion() -> void:
	if body is Node3D:
		move_3d.emit(Vector3.ZERO)
	elif body is Node2D:
		move_2d.emit(Vector2.ZERO)

func set_portal(id: String, enabled: bool) -> void:
	portal_overrides[id] = enabled
	if not enabled and portal_pending == id:
		portal_pending = ""
		target_set = false

func confirm_portal(id: String) -> void:
	# Game calls only after a successful, explicit transition; no teleport here.
	if portal_pending == id:
		portal_pending = ""
		target_set = false
		portal_overrides["confirmed:"+id] = true

func condition(c: Variant, depth: int = 0) -> Variant:
	# Null is unconditional; unknown stays null and cannot open doors.
	if c == null:
		return true
	if not c is Dictionary or depth > 12:
		return null
	if c.has("not"):
		var answer: Variant = condition(c["not"],depth+1)
		return not answer if answer is bool else null
	for kind in ["all","any"]:
		if c.has(kind):
			if not c[kind] is Array or c[kind].size()>128:
				return null
			var unknown := false
			for child in c[kind]:
				var answer: Variant = condition(child,depth+1)
				if answer == null:
					unknown = true
				elif kind=="all" and answer==false:
					return false
				elif kind=="any" and answer==true:
					return true
			return null if unknown else kind=="all"
	var k: Variant = c.get("key")
	if not k is String or not world_context.has(k):
		return null
	var a: Variant = world_context[k]
	var b: Variant = c.get("value")
	match c.get("op"):
		"eq": return a == b
		"ne": return a != b
		"lt","le","gt","ge":
			if not (a is float or a is int) or not (b is float or b is int):
				return null
			match c["op"]:
				"lt": return a<b
				"le": return a<=b
				"gt": return a>b
				"ge": return a>=b
	return null

func set_context(values: Dictionary) -> void:
	for key in values:
		if key is String and (values[key] is bool or values[key] is float or values[key] is int or values[key] is String):
			world_context[key] = values[key]
	set_game_seconds(game_seconds)

func emit_event(event_id: String, instance_id: String, payload: Dictionary = {}) -> bool:
	if loader == null or loader.record(event_id,"events").is_empty() or instance_id.is_empty() or known_events.has(instance_id) or known_events.size()>=4096:
		return false
	var event: Dictionary = loader.record(event_id,"events")
	if condition(event.get("condition")) != true:
		return false
	known_events[instance_id] = true
	event_received.emit(event_id,payload)
	# Game adapter owns high-level event interruption and interaction reservation.
	task_requested.emit(str(event.get("target_type","idle")),str(event.get("target_id","")))
	return true

func set_game_seconds(sec: int) -> void:
	game_seconds = maxi(0,sec)
	if agent.is_empty() or loader == null:
		return
	var schedule_id: Variant = agent.get("schedule_id")
	if schedule_id == null and agent.get("group_id") != null:
		schedule_id = loader.record(agent["group_id"],"population_groups").get("schedule_id")
	var s: Dictionary = loader.record(schedule_id,"schedules")
	var best: Dictionary = {}
	var day := int(game_seconds / 86400) % 7
	var tod := game_seconds % 86400
	for e in s.get("entries",[]):
		# Unsupported conditional entries are conservatively inactive.
		if condition(e.get("condition")) != true:
			continue
		var a := int(e["start"])
		var b := int(e["end"])
		var days: Array = e.get("days",[0,1,2,3,4,5,6])
		var today := false
		var yesterday := false
		for d in days:
			today = today or int(d)==day
			yesterday = yesterday or int(d)==(day+6)%7
		var valid := (today and tod >= a and tod < b) if a < b else ((today and tod >= a) or (yesterday and tod < b))
		if valid and (best.is_empty() or int(e.get("priority",0)) > int(best.get("priority",0))):
			best = e
	if not best.is_empty():
		scheduled=true
		if best.get("target_type") == "route":
			if route.get("id") != best.get("target_id"):
				select_route(best["target_id"])
		else:
			finished = true
			stop_motion()
			action_requested.emit(str(best.get("action","idle")))
			task_requested.emit(str(best.get("target_type","idle")),str(best.get("target_id","")))
			if best.get("target_type")=="interaction":interaction_requested.emit(str(best["target_id"]),str(best.get("action","interact")))

	elif scheduled:
		scheduled=false
		finished=true
		stop_motion()
		action_requested.emit("idle")

func fail_movement(reason: String) -> void:
	stop_motion()
	if blocked_reason != reason:
		blocked_reason = reason
		blocked.emit(reason)

func _physics_process(delta: float) -> void:
	if loader == null or route.is_empty() or not is_instance_valid(body) or finished:
		return
	if wait > 0:
		wait = maxf(0,wait-delta)
		stop_motion()
		return
	var nodes: Array = route["nodes"]
	var node: Dictionary = nodes[index]
	if previous_index >= 0:
		var previous := previous_index
		if previous >= 0 and previous < nodes.size():
			for s in route.get("segments",[]):
				if s.get("from") == nodes[previous]["id"] and s.get("to") == node["id"] or s.get("bidirectional",false) and s.get("to") == nodes[previous]["id"] and s.get("from") == node["id"]:
					var pid: Variant = s.get("portal_id")
					if pid != null:
						var link: Dictionary = loader.record(pid,"portals")
						if link.is_empty() or not portal_overrides.get(pid,link.get("enabled",false)) or condition(link.get("condition")) != true:
							fail_movement("Portal cerrado")
							return
						if not portal_overrides.get("confirmed:"+pid,false):
							stop_motion()
							if portal_pending != pid:
								portal_pending = pid
								portal_requested.emit(pid,loader.vec3(node["position"]))
							return
	var destination: Vector3 = loader.vec3(node["position"])
	var p: Dictionary = loader.record(agent.get("profile_id"),"profiles")
	var speed := minf(float(p.get("max_speed",1.0)),float(node["speed"]) if node.get("speed") != null else INF)
	var radius := float(node.get("arrival_radius",0.15))
	if body is Node3D:
		var actor := body as Node3D
		if actor.global_position.distance_to(destination) <= radius:
			on_arrival(node)
			return
		var next := destination
		if not preview_debug:
			if NavigationServer3D.map_get_iteration_id(nav.get_navigation_map()) == 0:
				return
			if not target_set:
				nav.target_position = destination
				target_set = true
			next = nav.get_next_path_position()
			if nav.is_navigation_finished() or not nav.is_target_reachable():
				fail_movement("Sin camino 3D")
				return
		var velocity := (next-actor.global_position).normalized()*speed
		if not preview_debug and nav.avoidance_enabled:
			nav.velocity = velocity # game connects velocity_computed to locomotion
		else:
			move_3d.emit(velocity)
	elif body is Node2D:
		var actor := body as Node2D
		var dest2: Vector2 = loader.vec2(node["position"],pixels_per_meter)
		if actor.global_position.distance_to(dest2) <= radius*pixels_per_meter:
			on_arrival(node)
			return
		var next := dest2
		if not preview_debug:
			if NavigationServer2D.map_get_iteration_id(nav.get_navigation_map()) == 0:
				return
			if not target_set:
				nav.target_position = dest2
				target_set = true
			next = nav.get_next_path_position()
			if nav.is_navigation_finished() or not nav.is_target_reachable():
				fail_movement("Sin camino 2D")
				return
		var velocity := (next-actor.global_position).normalized()*speed*pixels_per_meter
		if not preview_debug and nav.avoidance_enabled:
			nav.velocity = velocity
		else:
			move_2d.emit(velocity)
	blocked_reason = ""

func on_arrival(node: Dictionary) -> void:
	stop_motion()
	arrived.emit(node["id"])
	action_requested.emit(str(node.get("action_enter","idle")))
	if node.get("interaction_id") != null:interaction_requested.emit(str(node["interaction_id"]),str(node.get("action_enter","interact")))
	wait = float(node.get("wait",0)) + float(node.get("action_duration",0))
	target_set = false
	portal_overrides.erase("confirmed:"+portal_pending)
	# clear consumed portal confirmations at node arrival
	for k in portal_overrides.keys():
		if str(k).begins_with("confirmed:"):
			portal_overrides.erase(k)
	previous_index = index
	if route.get("type") in ["branched","weighted_patrol","wander"]:
		var candidates: Array = []
		var total := 0.0
		for seg in route.get("segments",[]):
			var target: Variant = null
			if seg.get("from")==node["id"]:
				target=seg.get("to")
			elif seg.get("bidirectional",false) and seg.get("to")==node["id"]:
				target=seg.get("from")
			if target != null and condition(seg.get("condition"))==true:
				var weight := maxf(0,float(seg.get("weight",1)))
				if weight>0:
					candidates.append([target,weight])
					total+=weight
		if candidates.is_empty():
			finished=true
			fail_movement("Sin rama habilitada")
			return
		var pick := rng.randf()*total
		var target: Variant = candidates[-1][0]
		for candidate in candidates:
			pick-=float(candidate[1])
			if pick<=0:
				target=candidate[0]
				break
		for i in range(route["nodes"].size()):
			if route["nodes"][i]["id"]==target:
				index=i
				return
		fail_movement("Rama inválida")
		finished=true
		return
	index += direction
	if index >= route["nodes"].size() or index < 0:
		match route.get("type"):
			"loop": index = 0
			"pingpong":
				direction *= -1
				index = clampi(index + 2*direction,0,route["nodes"].size()-1)
			_:
				finished = true
