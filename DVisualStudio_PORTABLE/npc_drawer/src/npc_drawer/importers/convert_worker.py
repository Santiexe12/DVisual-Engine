"""Standalone Blender script, invoked ONLY on explicit trusted local conversion."""
import sys
from pathlib import Path
import bpy
src,dst=sys.argv[sys.argv.index("--")+1:]
ext=Path(src).suffix.lower()
bpy.ops.wm.read_factory_settings(use_empty=True)
if ext==".blend":bpy.ops.wm.open_mainfile(filepath=src,load_ui=False,use_scripts=False)
elif ext==".fbx":bpy.ops.import_scene.fbx(filepath=src,use_anim=False)
elif ext==".dae":bpy.ops.wm.collada_import(filepath=src)
elif ext==".stl":bpy.ops.wm.stl_import(filepath=src)
elif ext==".ply":bpy.ops.wm.ply_import(filepath=src)
else:raise ValueError("No converter available for "+ext)
bpy.ops.export_scene.gltf(filepath=dst,export_format="GLB",export_animations=False,export_skins=False,export_morph=False,export_materials="NONE",export_cameras=False,export_lights=False)
