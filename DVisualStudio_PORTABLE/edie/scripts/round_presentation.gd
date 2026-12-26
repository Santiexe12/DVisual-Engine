extends RefCounted

const POSTERS := "res://assets/ui/rondas/"
const VOICES := "res://audio/voces/locutor/"


static func texture_for(round_key: String) -> Texture2D:
	if round_key.is_empty():
		return null
	for extension: String in [".tres", ".png", ".webp", ".svg"]:
		var path := POSTERS + round_key + extension
		if ResourceLoader.exists(path):
			var texture := load(path) as Texture2D
			if texture:
				return texture
	return null


static func play_voice(host: Node, round_key: String) -> void:
	var siege := host.get_tree().get_first_node_in_group("siege_events")
	if siege and siege.has_method("say"):
		siege.call("say", round_key, 3, "round")
		return
	for stem: String in [round_key, "round"]:
		for extension: String in [".ogg", ".wav", ".mp3"]:
			var path := VOICES + stem + extension
			if not ResourceLoader.exists(path):
				continue
			var stream := load(path) as AudioStream
			if not stream:
				continue
			var voice := AudioStreamPlayer.new()
			voice.stream = stream
			voice.bus = "Voices" if AudioServer.get_bus_index("Voices") >= 0 else "Master"
			voice.pitch_scale = 0.94
			host.add_child(voice)
			voice.finished.connect(voice.queue_free)
			voice.play()
			return


static func present(host: Node, number: int, title: String, subtitle: String,
		color: Color, roulette: Node) -> void:
	var tree := host.get_tree()
	# La señal finished de la ruleta se emite al elegir el resultado, antes de ocultarla.
	while is_instance_valid(roulette) and (roulette.get("_busy") == true or tree.paused):
		await tree.process_frame
		if not is_instance_valid(host) or not host.is_inside_tree():
			return
		if host.get("wave") != number or host.get("busy") != true:
			return
	var round_key := "round-%02d" % number
	var survival := tree.root.get_node("Survival")
	survival.call("announce", title, subtitle, color, 2.0, round_key)
	play_voice(host, round_key)
