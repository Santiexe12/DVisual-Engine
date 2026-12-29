extends SceneTree

func _initialize():
    var scene = load("res://FaceMap.glb").instantiate()
    root.add_child(scene)
    await process_frame
    print(scene.get_node("Armature/Skeleton3D/body").get_class())
    var player = scene.find_child("*AnimationPlayer*", true, false) as AnimationPlayer
    var bones = scene.find_children("*","Skeleton3D",true,false)
    if not player or bones.is_empty() or not player.has_animation("FaceMap"):
        print("Missing rig or take")
        quit(3)
        return
    var anim = player.get_animation("FaceMap")
    var checks = {"blink":false,"smile":false,"mouth_open":false,"surprise":false,"head":false,"index":false}
    print("player root ",player.root_node," ",player.get_node(player.root_node))
    player.play("FaceMap")
    player.advance(0)
    var meshes = scene.find_children("*","MeshInstance3D",true,false)
    var sk = bones[0]
    var index = sk.find_bone("index_02_l")
    var head = sk.find_bone("head")
    var q0 = sk.get_bone_pose_rotation(index)
    var h0 = sk.get_bone_pose_rotation(head)
    player.seek(3.0,true)
    player.advance(0)
    var motion = index >= 0 and q0.angle_to(sk.get_bone_pose_rotation(index)) > 0.01 and h0.angle_to(sk.get_bone_pose_rotation(head)) > 0.01
    var active = 0
    for mesh in meshes:
        for j in mesh.get_blend_shape_count():
            if mesh.get_blend_shape_value(j)>0.1:
                active += 1
    print("actual motion=",motion," active shapes=",active)
    for i in anim.get_track_count():
        var path = str(anim.track_get_path(i)).to_lower()
        var changed = false
        for k in anim.track_get_key_count(i):
            if anim.track_get_key_value(i,k) != anim.track_get_key_value(i,0):
                changed = true
                break
        for key in checks:
            if path.contains(key) and changed:
                checks[key] = true
    print("FaceMap ",checks," bones=",bones[0].get_bone_count()," duration=",anim.length)
    quit(4 if checks.values().has(false) or not motion or active < 4 else 0)
