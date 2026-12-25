"""Generate a deterministic rig with distinct real morph deltas, skinning and body/prop animation."""
import bpy
from pathlib import Path
import sys
out=Path(sys.argv[sys.argv.index("--")+1])
bpy.ops.wm.read_factory_settings(use_empty=True)
mesh=bpy.data.meshes.new("FaceMesh")
mesh.from_pydata([(-1,0,0),(1,0,0),(-1,0,1),(1,0,1),(0,0,2)],[],[(0,1,3,2),(2,3,4)])
obj=bpy.data.objects.new("Face",mesh);bpy.context.collection.objects.link(obj)
mat=bpy.data.materials.new("Skin");mat.diffuse_color=(.8,.4,.2,1);obj.data.materials.append(mat)
obj.shape_key_add(name="Basis")
for i,name in enumerate(("eyeBlinkLeft","eyeBlinkRight","jawOpen","mouthSmileLeft","mouthSmileRight",
                           "browInnerUp","viseme_A","viseme_E","viseme_I","viseme_O","viseme_U","viseme_MBP","viseme_FV","viseme_S","Unedited")):
    k=obj.shape_key_add(name=name);k.data[i%5].co[i%3]+=.08+i*.01
    if name=="Unedited": k.value=.23
armdata=bpy.data.armatures.new("BodyRig")
arm=bpy.data.objects.new("BodyRig",armdata);bpy.context.collection.objects.link(arm);bpy.context.view_layer.objects.active=arm;arm.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
root=armdata.edit_bones.new("Root");root.head=(0,0,0);root.tail=(0,0,1)
head=armdata.edit_bones.new("Head");head.head=(0,0,1);head.tail=(0,0,2);head.parent=root
if "--bone" in sys.argv[sys.argv.index("--")+1:]:
    jaw=armdata.edit_bones.new("JawControl");jaw.head=(0,0,1.7);jaw.tail=(0,0,2);jaw.parent=head
bpy.ops.object.mode_set(mode="OBJECT")
mod=obj.modifiers.new("Skin","ARMATURE");mod.object=arm
for name,indices in ((("Root",[0,1]),("Head",[2,3]),("JawControl",[4])) if "--bone" in sys.argv[sys.argv.index("--")+1:] else (("Root",[0,1]),("Head",[2,3,4]))):
    g=obj.vertex_groups.new(name=name);g.add(indices,1.0,"REPLACE")
scene=bpy.context.scene;scene.render.fps=30;scene.frame_start=0;scene.frame_end=60
p=arm.pose.bones["Root"];p.rotation_mode="QUATERNION"
for f,x in ((0,0),(30,.5),(60,1)):
    p.location.x=x;p.keyframe_insert(data_path="location",frame=f)
    p.rotation_quaternion=(1,0,0,0);p.keyframe_insert(data_path="rotation_quaternion",frame=f)
arm.animation_data.action.name="Body"
scene.frame_set(0)
bpy.ops.export_scene.gltf(filepath=str(out),export_format="GLB",export_animations="--static" not in sys.argv[sys.argv.index("--")+1:],export_animation_mode="SCENE",
                          export_frame_range=True,export_force_sampling=True,export_morph=True,export_skins=True)
