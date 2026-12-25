"""Ruta O2 reducida, conserva solo cachés verificadas en el directorio de prueba."""
import sys,json,subprocess
from pathlib import Path
root=Path.cwd()
sys.path[:0]=[str(root),str(root/'character_core/src'),str(root/'multicam_mocap_core/src'),str(root/'optimization_core/src')]
from optimization_core.core import Project
from optimization_core import preview
from optimization_core.util import sha
from PIL import Image
import numpy as np

def prepare(folder):
    folder.mkdir(parents=True,exist_ok=True)
    fixture=Path('optimization_core/tests/make_fixtures.py')
    generator=folder/'fixture.py'
    generator.write_text(fixture.read_text(encoding='utf8').split('# Editable incompatible graph')[0],encoding='utf8')
    subprocess.run(['blender','-b','--factory-startup','--python-exit-code','5','--python',str(generator),'--',str(folder)],check=True,stdout=subprocess.DEVNULL)
    src=next(folder.glob('*.glb'))
    digest=sha(src)
    p=Project.create(folder/'project')
    report=p.inspect(src)
    recipe=p.plan(report,"mobile_light",dict(ratio=.45,max_texture=64,lods=[.5],samples=400,formats=["glb"]))
    result=p.optimize(report,recipe)
    assert p.validate(result)["valid"]
    pairs=[preview.fetch(p,report),preview.fetch(p,report,result=result,lod=1)]
    assert sha(src)==digest and p.validate(result)["valid"]
    counts=[report["totals"]["triangles"],result["levels"][1]["after"]["triangles"]]
    assert counts[0]>counts[1]
    (folder/'cache.json').write_text(json.dumps([[str(x),y] for x,y in pairs]+[counts]))
    print(counts)
def check(folder,out):
    from optimization_core.editor.view import SurfaceRenderer,AssetCamera,bounds
    a,b,counts=json.loads((folder/'cache.json').read_text())
    assets=[preview.load((Path(path),meta)) for path,meta in (a,b)]
    cam=AssetCamera()
    cam.fit(bounds(assets[0]),aspect=1.5)
    r=SurfaceRenderer()
    try:
        images=[]
        for asset,count,name in zip(assets,counts,('Original','LOD1')):
            assert sum(g["vertices"]//3 for g in asset[0]["frames"][0])==count
            image=r.draw_asset(asset,0,cam,720,480,wire=True)
            Image.fromarray(image).save(out/(name+'.png'))
            images.append(image)
            part=r.draw_asset(asset,0,cam,720,480,part='Accessory',wire=True)
            assert np.any(part!=image) and np.any(part!=r.draw_asset(asset,0,cam,720,480,part='absent'))
            r.draw_asset(asset,0,cam,720,480)
        assert np.any(images[0]!=images[1])
        uploads=r.uploads
        assert uploads>0
        r.draw_asset(assets[0],0,cam,720,480)
        assert uploads==r.uploads
        print("PASS LOD",counts,"texturas",uploads,r.texture_bytes)
    finally:r.close()
if __name__=='__main__':
    folder=Path(sys.argv[1]).resolve()
    if not (folder/'cache.json').exists():prepare(folder)
    if len(sys.argv)>2:check(folder,Path(sys.argv[2]))
