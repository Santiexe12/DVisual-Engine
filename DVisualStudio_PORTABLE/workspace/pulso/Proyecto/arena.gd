extends Node3D

const DUMMY = preload("res://assets/Dummy_Base.gltf")
const BOX = preload("res://assets/Box_A.gltf")
const PILLAR = preload("res://assets/Pillar_A.gltf")
const BARREL = preload("res://assets/Barrel_A.gltf")
const ICE = Color("62ffe6")
const SUN = Color("ff9255")
const INK = Color("0a1827")
const STEEL = Color("31445b")
const WHITE = Color("f3f6fa")
const SPAWN = Vector3(0,0.05,8)
const GUIDE = Vector3(-2,0,5)
var player = CharacterBody3D.new()
var eye = Camera3D.new()
var env = Environment.new()
var ui = CanvasLayer.new()
var panel = VBoxContainer.new()
var shade = ColorRect.new()
var hud = Control.new()
var stats: Label
var hint: Label
var cross: Label
var clock: Label
var mode = "menu"

var instructor: Node3D
var targets = []
var lights = []
var bases = []
var current = 0
var elapsed = 0.0
var left = 0.0
var timed = false
var score = 0
var shots = 0
var cooldown = 0.0
var notice = ""
var notice_time = 0.0
var sensitivity = 0.0025
var sounds = []
var materials = {}

func _ready():
	build()
	make_ui()
	for freq in [320,940,570]:
		var sound = AudioStreamPlayer.new()
		var wave = AudioStreamWAV.new()
		wave.format = AudioStreamWAV.FORMAT_16_BITS
		wave.mix_rate = 22050
		var data = PackedByteArray()
		data.resize(5292)
		for i in 2646:
			var t = i / 22050.0
			data.encode_s16(i*2,int(8400*sin(TAU*freq*t*(1.0-2.3*t))*exp(-32*t)*min(1,t*500)))
		wave.data = data
		sound.stream = wave
		add_child(sound)
		sounds.append(sound)
	main_menu()
	if "--prueba" in OS.get_cmdline_user_args(): test_run.call_deferred()

func material(c: Color, power = 0.0):
	var key = str(c)+str(power)
	if not materials.has(key):
		var m = StandardMaterial3D.new()
		m.albedo_color = c
		m.roughness = 0.45
		m.metallic = 0.16
		if power > 0:
			m.emission_enabled = true
			m.emission = c
			m.emission_energy_multiplier = power
		materials[key] = m
	return materials[key]

func solid(pos, size):
	var b = StaticBody3D.new()
	add_child(b)
	b.position = pos
	var col = CollisionShape3D.new()
	col.shape = BoxShape3D.new()
	col.shape.size = size
	b.add_child(col)
	return b

func block(pos, size, color, collision = false, power = 0.0):
	var item = MeshInstance3D.new()
	item.mesh = BoxMesh.new()
	item.mesh.size = size
	item.material_override = material(color,power)
	add_child(item)
	item.position = pos
	if collision:
		solid(pos,size)
	return item

func model(asset, pos, factor = 1.0):
	var obj = asset.instantiate()
	add_child(obj)
	obj.position = pos
	obj.scale = Vector3.ONE*factor
	return obj

func sign3(title,pos,scale_px,tint):
	var l = Label3D.new()
	l.text = title
	l.font_size = 96
	l.pixel_size = scale_px
	l.outline_size = 0
	l.modulate = tint
	l.shaded = false
	add_child(l)
	l.position = pos
	return l

func build():
	var world = WorldEnvironment.new()
	add_child(world)
	world.environment = env
	env.background_mode = Environment.BG_SKY
	env.sky = Sky.new()
	var sky = ProceduralSkyMaterial.new()
	sky.sky_top_color = Color("284579")
	sky.sky_horizon_color = Color("ffb683")
	sky.ground_horizon_color = sky.sky_horizon_color
	sky.sky_curve = 0.26
	env.sky.sky_material = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("b1ceff")
	env.ambient_light_energy = 0.66
	env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = 1.05
	env.glow_enabled = true
	env.glow_intensity = 0.65
	var sun = DirectionalLight3D.new()
	add_child(sun)
	sun.rotation_degrees = Vector3(-38,32,0)
	sun.light_color = Color("ffd1a8")
	sun.light_energy = 2.2
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 38
	block(Vector3(0,-0.2,0),Vector3(24,0.4,24),STEEL,true)
	for i in range(-5,6):
		block(Vector3(i*2,0.002,0),Vector3(0.018,0.003,24),INK)
		block(Vector3(0,0.002,i*2),Vector3(24,0.003,0.018),INK)
	for s in [-1,1]:
		block(Vector3(s*12,1.75,0),Vector3(0.6,3.5,24),INK,true)
		block(Vector3(0,1.75,s*12),Vector3(24,3.5,0.6),INK,true)
		block(Vector3(s*11.67,1,0),Vector3(0.06,0.055,24),SUN,false,2.0)
		for j in range(-10,11,4):
			model(PILLAR,Vector3(s*11.3,0,j))
			solid(Vector3(s*11.3,2,j),Vector3(0.65,4,0.65))
			block(Vector3(s*13,0,j),Vector3(2,10+4*cos(j),2.8),STEEL)
		for j in [3,7]:
			model(BOX,Vector3(s*9,0,j),3)
			solid(Vector3(s*9,0.75,j),Vector3(1.4,1.5,1.4))
			model(BARREL,Vector3(s*7.7,0.5,j))
			solid(Vector3(s*7.7,0.5,j),Vector3.ONE)
		block(Vector3(s*5,0.01,6),Vector3(0.075,0.01,12),ICE,false,1.5)
	for i in 15:
		block(Vector3(-21+3*i,-1,-18-2*cos(i)),Vector3(2.6,11+6*sin(i*7.7),4),Color("526280"))
	for i in 3:
		var x = (i-1)*7
		block(Vector3(x,2.7,-11.55),Vector3(6.8,5.4,0.6),STEEL,true)
		sign3("0"+str(i+1),Vector3(x,3.9,-11.2),0.021,WHITE)
		block(Vector3(x,5.4,-11.3),Vector3(6.7,0.09,0.5),SUN,false,3.0)
		for side in [-1,1]:
			block(Vector3(x+side*3.16,2.5,-11.15),Vector3(0.07,5,0.18),ICE,false,2.0)
	for p in [Vector3(0,0,-7),Vector3(-7,0,-7),Vector3(6,0,-3),Vector3(-5,0,-2),Vector3(7,0,-8)]:
		var body = solid(p+Vector3.UP,Vector3(1.22,2,0.68))
		var doll = model(DUMMY,p,0.96)
		doll.reparent(body)
		doll.rotation.y = PI
		targets.append(body)
		bases.append(body.position)
		var lamp = block(p+Vector3.UP*2.45,Vector3(0.96,0.1,0.1),SUN)
		lamp.reparent(body)
		lights.append(lamp)
	instructor = model(DUMMY,GUIDE,0.96)
	var badge = instructor.find_child("Dummy_Target",true,false)
	if badge: badge.hide()
	solid(GUIDE+Vector3.UP,Vector3(1.1,2,0.72))
	var nameplate = sign3("NOVA   /   E",GUIDE+Vector3.UP*2.32,0.003,ICE)
	nameplate.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	nameplate.outline_size = 10
	var fill = OmniLight3D.new()
	add_child(fill)
	fill.position = GUIDE+Vector3(0,2,1.1)
	fill.light_color = ICE
	fill.light_energy = 1.5
	fill.omni_range = 4
	add_child(player)
	var shape = CollisionShape3D.new()
	shape.shape = CapsuleShape3D.new()
	shape.shape.height = 1.78
	shape.shape.radius = 0.36
	shape.position.y = 0.9
	player.add_child(shape)
	player.add_child(eye)
	eye.position.y = 1.56
	eye.fov = 73
	eye.current = true

func label_at(txt,x,y,w,h,sz,col,align=HORIZONTAL_ALIGNMENT_LEFT):
	var l = Label.new()
	hud.add_child(l)
	l.position = Vector2(x,y)
	l.size = Vector2(w,h)
	l.horizontal_alignment = align
	l.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	l.add_theme_font_size_override("font_size",sz)
	l.add_theme_color_override("font_color",col)
	l.add_theme_color_override("font_outline_color",INK)
	l.add_theme_constant_override("outline_size",6)
	l.text = txt
	return l

func make_ui():
	add_child(ui)
	ui.add_child(hud)
	stats = label_at("",36,28,600,54,23,WHITE)
	clock = label_at("",800,28,440,54,26,ICE,HORIZONTAL_ALIGNMENT_RIGHT)
	hint = label_at("",20,627,1240,60,21,WHITE,HORIZONTAL_ALIGNMENT_CENTER)
	cross = label_at("+",616,336,48,48,31,WHITE,HORIZONTAL_ALIGNMENT_CENTER)
	ui.add_child(shade)
	shade.color = Color("091624e8")
	shade.size = Vector2(546,720)
	ui.add_child(panel)
	panel.position = Vector2(54,65)
	panel.custom_minimum_size.x = 434
	panel.add_theme_constant_override("separation",13)

func line(txt,sz,col):
	var l = Label.new()
	l.add_theme_font_size_override("font_size",sz)
	l.add_theme_color_override("font_color",col)
	l.text = txt
	l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	panel.add_child(l)

func button(txt,fn):
	var b = Button.new()
	b.text = txt
	b.custom_minimum_size.y = 50
	b.alignment = HORIZONTAL_ALIGNMENT_LEFT
	b.add_theme_font_size_override("font_size",19)
	for state in ["normal","hover","pressed","focus"]:
		var style = StyleBoxFlat.new()
		style.bg_color = Color("20384d") if state=="normal" else Color("275969")
		style.border_width_left = 4
		style.border_color = ICE if state!="normal" else STEEL
		style.content_margin_left = 18
		b.add_theme_stylebox_override(state,style)
	panel.add_child(b)
	b.pressed.connect(fn)
	if not panel.get_viewport().gui_get_focus_owner():
		b.grab_focus()

func screen(state,title,body):
	mode = state
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
	hud.hide()
	shade.show()
	panel.show()
	for child in panel.get_children():
		panel.remove_child(child)
		child.queue_free()
	line("D’VISUAL ENGINE     /     ARENA  03",16,ICE)
	line(title,49,WHITE)
	line(body,20,Color("c3d4e6"))
	line(" ",6,ICE)

func main_menu():
	player.position = SPAWN
	player.rotation.y = 0
	eye.rotation.x = 0
	set_active(0)
	screen("menu","PULSO","Campo de precisión  /  01 jugador\nHabla con Nova o apunta al maniquí con la barra turquesa.")
	button("Jugar   /   Práctica libre",start.bind(false))
	button("Reto de 45 segundos",start.bind(true))
	button("Ajustes y controles",settings.bind(true))
	button("Salir",get_tree().quit)
	line("WASD  Moverte     •     Ratón  Apuntar\nClic  Disparar     •     E  Hablar",16,ICE)

func settings(from_menu):
	screen("settings","Ajustes","WASD para moverte, Mayús para correr y espacio para saltar. Clic para disparar. E para hablar. Esc para pausar. F12 guarda una captura con el HUD.")
	line("Exposición",17,ICE)
	slider(0.55,1.8,0.05,env.tonemap_exposure,func(v): env.tonemap_exposure=v)
	line("Sensibilidad del ratón",17,ICE)
	slider(0.0008,0.005,0.0001,sensitivity,func(v): sensitivity=v)
	var glow = CheckButton.new()
	glow.text = "Resplandor"
	glow.button_pressed = env.glow_enabled
	glow.toggled.connect(func(v): env.glow_enabled=v)
	panel.add_child(glow)
	button("Volver",main_menu if from_menu else pause_game)

func slider(low,high,inc,val,fn):
	var s = HSlider.new()
	s.min_value = low
	s.max_value = high
	s.step = inc
	s.value = val
	s.custom_minimum_size.y = 30
	s.value_changed.connect(fn)
	panel.add_child(s)

func play():
	mode = "play"
	panel.hide()
	shade.hide()
	hud.show()
	Input.mouse_mode = Input.MOUSE_MODE_CAPTURED

func start(challenge):
	timed = challenge
	shots = 0
	score = 0
	left = 45.0
	elapsed = 0
	cooldown = 0
	player.position = SPAWN
	player.velocity = Vector3.ZERO
	player.rotation.y = 0
	eye.rotation.x = 0
	for i in targets.size():
		targets[i].position = bases[i]
	set_active(0)
	play()
	flash("Acierta en el maniquí con la barra turquesa",2.6)

func pause_game():
	screen("pause","Pausa","El reloj está detenido.")
	button("Continuar",play)
	button("Reiniciar",start.bind(timed))
	button("Ajustes y controles",settings.bind(false))
	button("Menú principal",main_menu)

func talk(help=false):
	sounds[2].play()
	screen("talk","Nova","Mira la barra de luz sobre cada maniquí. Solo cuenta el turquesa. Cuando aciertes, cambiará el objetivo. Puedes acercarte para facilitar el tiro." if help else "¿Quieres calentar un poco o probamos tu puntería contra el reloj? En el reto, los maniquíes se mueven y tienes 45 segundos.")
	if not help: button("¿Cómo sé a cuál disparar?",talk.bind(true))
	button("Empezar reto de 45 segundos",start.bind(true))
	button("Nueva práctica libre",start.bind(false))
	button("Volver a la arena",play)

func results():
	var accuracy = roundi(100.0*score/maxi(shots,1))
	screen("results","Tiempo","%d aciertos en %d disparos\nPrecisión del %d %%" % [score,shots,accuracy])
	button("Repetir reto",start.bind(true))
	button("Práctica libre",start.bind(false))
	button("Menú principal",main_menu)

func set_active(n):
	current = n
	for i in lights.size():
		lights[i].material_override = material(ICE,4.0) if i==n else material(SUN,0.4)

func flash(msg,duration):
	notice = msg
	notice_time = duration

func nearby():
	return player.position.distance_to(GUIDE)<4.2

func fire():
	if cooldown>0: return
	cooldown = 0.16
	shots += 1
	var origin = eye.global_position
	var to = origin-eye.global_basis.z*60
	var query = PhysicsRayQueryParameters3D.create(origin,to,1,[player.get_rid()])
	var hit = get_world_3d().direct_space_state.intersect_ray(query)
	var good = hit.get("collider")==targets[current]
	if good:
		score += 1
		set_active((current+2+score%2+int(score%3==0))%5)
		flash("+1    /    Impacto",0.55)
		sounds[1].play()
	else:
		flash("Busca la barra turquesa" if hit.get("collider") in targets else "Fuera del blanco",0.5)
		sounds[0].play()
	cross.modulate = ICE if good else SUN
	var a = origin+eye.global_basis*Vector3(0.24,-0.19,-0.38)
	var end = hit.get("position",to)
	var trail = block((a+end)*0.5,Vector3(0.013,0.013,a.distance_to(end)),ICE if good else SUN,false,3)
	trail.look_at(end)
	get_tree().create_timer(0.075).timeout.connect(trail.queue_free)

func capture():
	if DisplayServer.get_name()=="headless": return
	await RenderingServer.frame_post_draw
	var path = "user://Pulso_"+Time.get_datetime_string_from_system().replace(":","-")+"_"+str(Time.get_ticks_msec())+".png"
	var err = get_viewport().get_texture().get_image().save_png(path)
	flash("Captura guardada en la carpeta de usuario" if err==OK else "No se pudo guardar la captura",2.0)

func _unhandled_input(event):
	if event.is_action_pressed("ui_cancel"):
		match mode:
			"play": pause_game()
			"pause","talk": play()
			"settings": panel.get_child(-1).pressed.emit()
			"results": main_menu()
		return
	if mode!="play": return
	if event is InputEventMouseMotion:
		player.rotate_y(-event.relative.x*sensitivity)
		eye.rotation.x = clampf(eye.rotation.x-event.relative.y*sensitivity,-1.45,1.45)
	if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
		fire()
	if event is InputEventKey and event.pressed and not event.echo:
		match event.keycode:
			KEY_E:
				if nearby(): talk()
				else: flash("Acércate a Nova para hablar",1.3)
			KEY_SPACE:
				if player.is_on_floor(): player.velocity.y = 5.4
			KEY_F12: capture()

func _notification(what):
	if what==NOTIFICATION_APPLICATION_FOCUS_OUT and mode=="play": pause_game()

func _physics_process(delta):
	var toward = player.position-GUIDE
	instructor.rotation.y = atan2(-toward.x,-toward.z)
	if mode!="play": return
	elapsed += delta
	if timed:
		left = maxf(0,left-delta)
		if left<=0:
			results()
			return
		for i in targets.size():
			targets[i].position.x = bases[i].x+1.52*sin(elapsed*(1.2+0.1*i)+i)
	for t in targets:
		var v = player.position-t.position
		t.rotation.y = atan2(v.x,v.z)
	var dir = Vector3(int(Input.is_key_pressed(KEY_D))-int(Input.is_key_pressed(KEY_A)),0,int(Input.is_key_pressed(KEY_S))-int(Input.is_key_pressed(KEY_W)))
	dir = player.basis*dir.normalized()*(7.5 if Input.is_key_pressed(KEY_SHIFT) else 4.5)
	player.velocity.x = dir.x
	player.velocity.z = dir.z
	player.velocity.y -= 16*delta
	player.move_and_slide()
	cooldown -= delta
	if cooldown<=0: cross.modulate = WHITE
	notice_time -= delta
	stats.text = "ACIERTOS   %02d     /     TIROS   %02d" % [score,shots]
	clock.text = "%02d s" % ceili(left) if timed else "PRÁCTICA LIBRE"
	hint.text = notice if notice_time>0 else ("[ E ]   Hablar con Nova" if nearby() else "Clic   Disparar      /      Esc   Pausa")

func check(ok,desc):
	if not ok:
		push_error(desc)
		get_tree().quit(1)
	else:
		print("OK ",desc)

func test_run():
	check(mode=="menu" and targets.size()==5 and instructor.find_child("Dummy_Head",true,false)!=null,"modelos y menú")
	panel.get_child(4).pressed.emit()
	await get_tree().physics_frame
	for tick in 15: await get_tree().physics_frame
	check(player.is_on_floor() and mode=="play" and nearby(),"aparición, suelo y proximidad")
	var key = InputEventKey.new()
	key.keycode = KEY_E
	key.pressed = true
	_unhandled_input(key)
	check(mode=="talk" and not hud.visible,"diálogo")
	panel.get_child(4).pressed.emit()
	check(panel.get_child(2).text.begins_with("Mira"),"respuesta del instructor")
	play()
	fire()
	check(score==1 and shots==1 and current!=0,"impacto por raycast y cambio de objetivo")
	for tick in 14: await get_tree().physics_frame
	fire()
	check(score==1 and shots==2,"tiro incorrecto")
	start(true)
	for tick in 12: await get_tree().physics_frame
	check(targets[0].position!=bases[0] and left<45,"reto móvil")
	pause_game()
	var before = left
	settings(false)
	for tick in 5: await get_tree().physics_frame
	check(before==left,"reloj pausado")
	play()
	left=0.05
	for tick in 10: await get_tree().physics_frame
	check(mode=="results","fin del reto")
	start(false)
	check(score==0 and shots==0 and current==0 and targets[0].position==bases[0] and player.position==SPAWN,"reinicio")
	main_menu()
	await get_tree().process_frame
	get_tree().quit()
