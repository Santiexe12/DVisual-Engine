# SPDX-License-Identifier: GPL-3.0-or-later
extends Marker3D
signal spoken(text: String)
@export var config: String
@export var model: PackedScene
@export var walk_clip := "walk"
@export var idle_clip := "idle"
@export_multiline var dialogue := ""
@export var voice: AudioStream
@export var seconds := 28800.0
@export_range(0,6) var day := 0
@export var clock_rate := 1.0
var spec: Dictionary
var route: Path3D
var offset := 0.0
var player: AnimationPlayer
var audio: AudioStreamPlayer3D
var label: Label3D
var paused := false
var wait_left := 0.0
var next_point := 1

func _ready():
    spec = JSON.parse_string(Marshalls.base64_to_utf8(config))
    if model:
        var visual := model.instantiate()
        add_child(visual)
        var players := visual.find_children("*","AnimationPlayer",true,false)
        if players: player = players[0]
    else:
        var marker := MeshInstance3D.new()
        marker.mesh = CapsuleMesh.new()
        marker.position.y = 1.0
        add_child(marker)

func interact():
    if paused: return
    if not label:
        label = Label3D.new()
        label.position.y = 2.3
        label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
        add_child(label)
    label.text = dialogue
    if voice:
        if not audio:
            audio = AudioStreamPlayer3D.new()
            add_child(audio)
        audio.stream = voice
        audio.play()
    spoken.emit(dialogue)
    paused = true
    await get_tree().create_timer(maxf(3.0,voice.get_length() if voice else 0.0)).timeout
    paused = false
    label.text = ""

func _clip(key: String):
    if player and player.has_animation(key) and (player.current_animation != key or not player.is_playing()):
        player.play(key,0.15)

func _process(delta: float):
    seconds += delta * maxf(clock_rate,0.0)
    day = (day + int(seconds / 86400)) % 7
    seconds = fposmod(seconds,86400.0)
    var target: String = spec.path
    for slot in spec.slots:
        var match_day := day
        var active: bool = seconds >= slot.start and seconds < slot.end
        if slot.start > slot.end:
            active = seconds >= slot.start or seconds < slot.end
            if seconds < slot.end: match_day = (day + 6) % 7
        if active and float(match_day) in slot.days:
            target = slot.path
            break
    wait_left -= delta
    if is_instance_valid(route) and route.name != target: wait_left = 0.0
    if paused or not spec.enabled or target.is_empty() or wait_left > 0:
        _clip(idle_clip)
        return
    if not is_instance_valid(route) or route.name != target:
        route = get_parent().get_node_or_null(target) as Path3D
        next_point = 1
        offset = 0
    if not route or not route.curve or route.curve.point_count < 2: return
    var curve := route.curve
    var length := curve.get_baked_length()
    if length <= 0.001: return
    offset += delta * spec.speed
    var stops: Array = spec.stops.get(target,[])
    if next_point < stops.size() and offset >= stops[next_point][0]:
        offset = stops[next_point][0]
        wait_left = stops[next_point][1]
        next_point += 1
    var point := route.to_global(curve.sample_baked(minf(offset,length)))
    var direction := point - global_position
    global_position = point
    direction.y = 0
    if direction.length_squared() > 0.000001: look_at(point + direction)
    _clip(walk_clip)
    if offset >= length:
        offset = 0
        next_point = 1
