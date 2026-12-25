"""Blender script: synthetic legal fixtures, not shipped generated files."""
import bpy, numpy as np, math, sys
from pathlib import Path
out=Path(sys.argv[sys.argv.index("--")+1]);out.mkdir(parents=True,exist_ok=True)
def clean():bpy.ops.wm.read_factory_settings(use_empty=True)
def image(name,a,space="sRGB"):
    h,w=a.shape[:2];im=bpy.data.images.new(name,w,h,alpha=True)
    im.colorspace_settings.name=space;im.pixels.foreach_set(a.astype(np.float32).ravel());im.update();im.pack();return im
def mat(name,rgba):
    m=bpy.data.materials.new(name);m.use_nodes=True;b=m.node_tree.nodes.get("Principled BSDF");b.inputs["Base Color"].default_value=rgba;return m,b
def node(m,im):
    n=m.node_tree.nodes.new("ShaderNodeTexImage");n.image=im;return n
def plane(name,n,materials):
    verts=[(x/n*2-1,y/n*2-1,0.) for y in range(n+1) for x in range(n+1)]
    faces=[(y*(n+1)+x,y*(n+1)+x+1,(y+1)*(n+1)+x+1,(y+1)*(n+1)+x) for y in range(n) for x in range(n)]
    me=bpy.data.meshes.new(name);me.from_pydata(verts,[],faces);me.update();o=bpy.data.objects.new(name,me);bpy.context.collection.objects.link(o)
    for m in materials:me.materials.append(m)
    uv=me.uv_layers.new(name="UVMap")
    for p in me.polygons:
        p.material_index=0 if p.center.x<0 or len(materials)==1 else 1
        for li in p.loop_indices:
            v=me.vertices[me.loops[li].vertex_index].co;uv.data[li].uv=((v.x+1)/2,(v.y+1)/2)
    return o
def export(path,nla=False):
    bpy.ops.export_scene.gltf(filepath=str(path),export_format="GLB",export_texcoords=True,export_normals=True,
          export_skins=True,export_morph=True,export_animations=nla,export_animation_mode="NLA_TRACKS",export_frame_range=False,export_force_sampling=True)
clean()
m,b=mat("Stone",(0.75,0.6,0.3,1));m2,b2=mat("Leaf",(0.3,.8,.2,1))
y,x=np.indices((128,128));data=np.ones((128,128,4),np.float32);data[...,:3]=[.75,.25,.1]
data[...,3]=(x<64)
tex=image("LeafColor",data);nt=node(m2,tex);m2.node_tree.links.new(nt.outputs["Color"],b2.inputs["Base Color"])
clip=m2.node_tree.nodes.new("ShaderNodeMath");clip.operation="GREATER_THAN";clip.inputs[1].default_value=.5;m2.node_tree.links.new(nt.outputs["Alpha"],clip.inputs[0]);m2.node_tree.links.new(clip.outputs[0],b2.inputs["Alpha"])
norm=np.ones_like(data);norm[...,:3]=[.5,.5,1.];ni=node(m,image("Normal",norm,"Non-Color"));nm=m.node_tree.nodes.new("ShaderNodeNormalMap");m.node_tree.links.new(ni.outputs["Color"],nm.inputs["Color"]);m.node_tree.links.new(nm.outputs["Normal"],b.inputs["Normal"])
rough=np.ones_like(data);rough[...,:3]=.65;roughn=node(m,image("Rough",rough,"Non-Color"));m.node_tree.links.new(roughn.outputs["Color"],b.inputs["Roughness"])
metal=np.ones_like(data);metal[...,:3]=.15;metn=node(m,image("Metal",metal,"Non-Color"));m.node_tree.links.new(metn.outputs["Color"],b.inputs["Metallic"])
p=plane("DensePanel",48,[m,m2]);empty=bpy.data.objects.new("Root",None);bpy.context.collection.objects.link(empty);p.parent=empty
bpy.ops.mesh.primitive_cube_add(size=.25,location=(1.5,0,0));c=bpy.context.object;c.name="Accessory";c.parent=empty;c.data.materials.append(m)
inst=c.copy();inst.data=c.data;bpy.context.collection.objects.link(inst);inst.name="AccessoryInstance";inst.location.y=.5
# AO is an ordinary glTF settings input, not a fake procedural map.
group=bpy.data.node_groups.new("glTF Material Output","ShaderNodeTree")
group.interface.new_socket("Occlusion",in_out="INPUT",socket_type="NodeSocketFloat");group.nodes.new("NodeGroupInput")
ao=m.node_tree.nodes.new("ShaderNodeGroup");ao.node_tree=group
occ=np.ones_like(data);occ[...,:3]=.8;occ_n=node(m,image("Occlusion",occ,"Non-Color"));m.node_tree.links.new(occ_n.outputs["Color"],ao.inputs["Occlusion"])
bpy.ops.wm.save_as_mainfile(filepath=str(out/"separate_maps.blend"))
export(out/"Estático {A} á.glb")
# Editable incompatible graph: preserve via BLEND, reject protected GLB.
noise=m.node_tree.nodes.new("ShaderNodeTexNoise");m.node_tree.links.new(noise.outputs["Fac"],b.inputs["Roughness"])
bpy.ops.wm.save_as_mainfile(filepath=str(out/"procedural.blend"))
# Simple armature and skin / real shape animation.
clean();bpy.context.scene.render.fps=30
rigdata=bpy.data.armatures.new("Humanoid");rig=bpy.data.objects.new("Humanoid",rigdata);bpy.context.collection.objects.link(rig)
bpy.context.view_layer.objects.active=rig;rig.select_set(True);bpy.ops.object.mode_set(mode="EDIT")
root=rigdata.edit_bones.new("Hips");root.head=(0,0,0);root.tail=(0,0,1)
arm=rigdata.edit_bones.new("Chest");arm.head=(0,0,1);arm.tail=(0,0,2);arm.parent=root;arm.use_connect=True
bpy.ops.object.mode_set(mode="OBJECT")
# 24 sides x 32 height rows, closed cylinder + simple morph on upper region.
verts=[];faces=[];sides=24;rows=32
for j in range(rows+1):
    z=2*j/rows
    for i in range(sides):
        t=2*math.pi*i/sides;verts.append((.24*math.cos(t),.24*math.sin(t),z))
for j in range(rows):
    for i in range(sides):faces.append((j*sides+i,j*sides+(i+1)%sides,(j+1)*sides+(i+1)%sides,(j+1)*sides+i))
faces.append(tuple(reversed(range(sides))));faces.append(tuple(rows*sides+i for i in range(sides)))
mesh=bpy.data.meshes.new("Skin");mesh.from_pydata(verts,[],faces);mesh.update();obj=bpy.data.objects.new("Body",mesh);bpy.context.collection.objects.link(obj)
obj.parent=rig;mod=obj.modifiers.new("Armature","ARMATURE");mod.object=rig
a=obj.vertex_groups.new(name="Hips");c=obj.vertex_groups.new(name="Chest")
for v in mesh.vertices:
    z=v.co.z;w=max(0,min(1,z-.5));a.add([v.index],1-w,"REPLACE");c.add([v.index],w,"REPLACE")
m,_=mat("SkinMat",(0.65,.32,.22,1));mesh.materials.append(m)
obj.shape_key_add(name="Basis");smile=obj.shape_key_add(name="Smile")
for v,p in zip(mesh.vertices,smile.data):
    if v.co.z>1.5:p.co.x+=.04*max(0,v.co.z-1.5)
pb=rig.pose.bones["Chest"];pb.rotation_mode="XYZ"
for frame,angle,value in ((1,0.,0.),(16,.5,1.),(31,0.,.15)):
    pb.rotation_euler[1]=angle;pb.keyframe_insert("rotation_euler",frame=frame)
    smile.value=value;smile.keyframe_insert("value",frame=frame)
for block in (rig,obj.data.shape_keys):
    ad=block.animation_data;act=ad.action;act.name="Bend" if block==rig else "Expression";act.use_fake_user=True
    t=ad.nla_tracks.new();t.name="Performance";strip=t.strips.new(act.name,1,act);ad.action=None;t.name="Performance"
bpy.context.scene.frame_set(1)
export(out/"Humanoide {clip} é.glb",True)
bpy.ops.wm.save_as_mainfile(filepath=str(out/"humanoid.blend"))
# Additional clean connected skin (no morphs) and six influences, tiny weights.
obj.shape_key_clear()
for poly in mesh.polygons:poly.use_smooth=True
ad=rig.animation_data;act=next(s.action for t in ad.nla_tracks for s in t.strips)
for t in list(ad.nla_tracks):ad.nla_tracks.remove(t)
ad.action=act;act.name="Bend"
bpy.context.view_layer.objects.active=rig;rig.select_set(True);bpy.ops.object.mode_set(mode="EDIT")
for i in range(4):
    bone=rigdata.edit_bones.new("Aux"+str(i));bone.head=(0,0,.25+i*.1);bone.tail=(0,0,.5+i*.1);bone.parent=rigdata.edit_bones["Hips"]
bpy.ops.object.mode_set(mode="OBJECT")
extra=[obj.vertex_groups.new(name="Aux"+str(i)) for i in range(4)]
for v in mesh.vertices:
    z=v.co.z;w=max(0,min(1,z-.5));a.add([v.index],.98*(1-w),"REPLACE");c.add([v.index],.98*w,"REPLACE")
    for group in extra:group.add([v.index],.005,"REPLACE")
bpy.context.scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out/"skin_only.blend"))
# External glTF fixture with real .bin and maps, all relative within source root.
clean();bpy.ops.import_scene.gltf(filepath=str(out/"Estático {A} á.glb"),disable_bone_shape=True)
external=out/"externo";external.mkdir(exist_ok=True)
bpy.ops.export_scene.gltf(filepath=str(external/"Panel á.gltf"),export_format="GLTF_SEPARATE",export_texture_dir="textures",export_animations=False)

# FBX input fixture (static untextured hierarchy not relying on GLB import)
clean();bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16);bpy.context.object.name="Sphere"
bpy.ops.export_scene.fbx(filepath=str(out/"sphere.fbx"),add_leaf_bones=False,bake_anim=False)
bpy.ops.wm.obj_export(filepath=str(out/"sphere.obj"),export_materials=False)
