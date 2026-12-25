"""Original synthetic ND1 fixtures; no third party assets. Run once."""
from pathlib import Path
import json,struct
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).parent
def dump(name,d):(ROOT/name).write_text(json.dumps(d,ensure_ascii=False),encoding="utf8")
def glb(name,d,bin):
    js=json.dumps(d,separators=(",",":")).encode();js+=b" "*((-len(js))%4);bin+=b"\0"*((-len(bin))%4)
    (ROOT/name).write_bytes(struct.pack("<4sII",b"glTF",2,12+8+len(js)+8+len(bin))+struct.pack("<I4s",len(js),b"JSON")+js+struct.pack("<I4s",len(bin),b"BIN\0")+bin)
def main():
    im=Image.new("RGB",(128,96),(34,61,86));dr=ImageDraw.Draw(im);dr.rectangle((5,8,60,40),fill=(90,180,130));dr.rectangle((66,48,119,87),fill=(195,110,66));dr.line((0,50,127,50),fill=(225,225,225),width=5)
    im.save(ROOT/"map.png");im.save(ROOT/"map.jpg",quality=95)
    atlas=Image.new("RGB",(32,16),(90,170,110));d=ImageDraw.Draw(atlas);d.rectangle((16,0,31,15),fill=(175,110,65));d.rectangle((0,0,3,7),fill=(255,255,255));atlas.save(ROOT/"atlas.png")
    (ROOT/"map.svg").write_text('''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 96"><g transform="translate(5,8)"><rect width="55" height="32" fill="#5ab482"/><circle cx="84" cy="20" r="12" fill="#c36e42"/><path d="M 0 55 L 110 55 Q 120 60 110 70 Z" fill="#ddeeff"/></g></svg>''')
    tile={"name":"atlas","firstgid":1,"tilewidth":16,"tileheight":16,"columns":2,"tilecount":2,"image":"atlas.png","tiles":[{"id":1,"objectgroup":{"objects":[{"x":2,"y":3,"width":10,"height":8}]}}]}
    m={"orientation":"orthogonal","infinite":True,"width":0,"height":0,"tilewidth":16,"tileheight":16,"tilesets":[tile],
       "layers":[{"type":"tilelayer","name":"suelo","chunks":[{"x":-2,"y":1,"width":2,"height":2,"data":[1,2,0,0x80000001]}]},
                 {"type":"objectgroup","name":"objects","offsetx":5,"objects":[{"id":1,"name":"door","x":3,"y":20,"width":5,"height":9,"rotation":90,"class":"collision"}]}]}
    dump("map.tmj",m)
    (ROOT/"map.tmx").write_text('''<map orientation="orthogonal" infinite="0" width="2" height="2" tilewidth="16" tileheight="16"><tileset firstgid="1" name="atlas" tilewidth="16" tileheight="16" tilecount="2" columns="2"><image source="atlas.png" width="32" height="16"/><tile id="1"><objectgroup><object id="1" x="2" y="3" width="10" height="8"/></objectgroup></tile></tileset><layer name="base" width="2" height="2"><data encoding="csv">1,2,2147483649,0</data></layer><objectgroup name="objects"><object id="1" x="3" y="20" width="5" height="9" class="collision"/></objectgroup></map>''')
    # Connected floors via wall but no shared horizontal surface. Bridge crosses XZ.
    lines=[];idx=0
    def plate(x,z,w,h,y):
        nonlocal idx
        lines.extend(f"v {a} {y} {b}" for a,b in [(x,z),(x,z+h),(x+w,z+h),(x+w,z)])
        lines.append(f"f {idx+1} {idx+2} {idx+3} {idx+4}");idx+=4
    lines.append("o bridge_and_building");plate(-3,-1,6,2,0);plate(-1,-3,2,6,3);plate(8,0,3,3,0);plate(8,0,3,3,4);plate(20,0,2,2,0)
    # wall connects actual shared vertical edges on building, classification splits.
    lines.append("f 9 13 14 10")
    (ROOT/"floors.obj").write_text("\n".join(lines)+"\n")
    v=np.array([[0,0,0],[0,0,1],[1,0,1],[1,0,0]],"<f4");f=np.array([0,1,2,0,2,3],"<u2");b=v.tobytes()+f.tobytes()
    g={"asset":{"version":"2.0"},"buffers":[{"byteLength":len(b)}],"bufferViews":[{"buffer":0,"byteLength":v.nbytes},{"buffer":0,"byteOffset":v.nbytes,"byteLength":f.nbytes}],
        "accessors":[{"bufferView":0,"componentType":5126,"count":4,"type":"VEC3"},{"bufferView":1,"componentType":5123,"count":6,"type":"SCALAR"}],
        "meshes":[{"primitives":[{"attributes":{"POSITION":0},"indices":1}]}],
        "nodes":[{"translation":[10,2,5],"children":[1,2]},{"name":"first","mesh":0,"scale":[3,2,4]},{"name":"second","mesh":0,"translation":[3,5,0],"scale":[-2,1,1]}],"scenes":[{"nodes":[0]}],"scene":0}
    glb("hierarchy.glb",g,b)
    g["buffers"][0]["uri"]="geometry.bin";dump("hierarchy.gltf",g);(ROOT/"geometry.bin").write_bytes(b)
    arr=np.array([[0,1000,2000],[3000,65535,5000],[6000,7000,8000]],np.uint16);Image.fromarray(arr).save(ROOT/"height.png");arr.astype(">u2").tofile(ROOT/"height.raw")
    # Height fixture with a separate valid region; full 2x2 cells.
    arr=np.arange(25,dtype=np.uint16).reshape(5,5)*1000;arr[0,0]=65535;Image.fromarray(arr).save(ROOT/"height.png");arr.astype(">u2").tofile(ROOT/"height.raw")
    neutral={"schema":"dvmap","schema_version":1,"coordinate_system":{"handedness":"left","up":"Z"},"units":"meter","layers":[{"key":"nav","name":"Nav","role":"navigation","vertices":[[0,0,0],[0,1,0],[1,1,0],[1,0,0]],"polygons":[[0,1,2,3]],"areas":[2],"level":"piso"}],"links":[{"name":"connection","start":[0,0,0],"end":[1,1,0]}]}
    dump("map.dvmap",neutral)
if __name__=="__main__":main()
