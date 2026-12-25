"""Prueba focal de opt-in estático: solo LOD lejano pierde morph deliberadamente."""
import argparse,subprocess,tempfile,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from optimization_core import Project
from optimization_core.runner import blender
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--blender",default="");args=ap.parse_args();exe,_=blender(args.blender)
    with tempfile.TemporaryDirectory(prefix="opt_optional_") as d:
        root=Path(d);source=root/"static.blend";script=root/"fixture.py"
        script.write_text('''import bpy,sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_grid_add(x_subdivisions=20,y_subdivisions=20,size=2)
o=bpy.context.object;o.name="MorphPanel";o.shape_key_add(name="Basis");k=o.shape_key_add(name="Bend")
for v in k.data:v.co.z=.1*v.co.x
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[sys.argv.index("--")+1])
''')
        subprocess.run([exe,"-b","-t","2","--disable-autoexec","--python-exit-code","9","--python",str(script),"--",str(source)],check=True)
        p=Project.create(root/"project");r=p.inspect(source,{"blender":exe})
        pl=p.plan(r,"mobile_light",dict(lods=[.5],drop_morphs_lod=[1],samples=200))
        result=p.optimize(r,pl,options={"blender":exe})
        assert result["levels"][0]["after"]["morph_count"]==1 and result["levels"][1]["after"]["morph_count"]==0
        assert result["levels"][1]["objects"][0]["dropped_morphs"]==["Bend"]
        p.export(result,"glb",destination=root/"out");assert p.validate(result)["valid"]
        print("PASS",[(x["lod"],x["after"]["triangles"],x["after"]["morph_count"]) for x in result["levels"]])
if __name__=="__main__":main()
