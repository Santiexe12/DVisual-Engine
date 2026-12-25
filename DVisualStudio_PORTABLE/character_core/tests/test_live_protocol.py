"""Valida binarios y mensajes sin un backend simulado como si fuera real."""
import uuid
import zipfile
import numpy as np
import pytest
from character_core.live import protocol as p

def data():
    f={"positions":np.zeros((3,3),np.float32),"normals":np.ones((3,3),np.float32),
       "colors":np.ones((1,4),np.float32),"shine":np.ones(1,np.float32),"modes":np.zeros(1,np.uint32)}
    t={"uv":np.zeros((3,2),np.float32),"indices":np.arange(3,dtype=np.uint32),
       "groups":np.array([[0,3]],np.uint32),"tex0":np.ones((4,4,4),np.uint8)}
    return f,t

def test_roundtrip(tmp_path):
    f,t=data()
    p.atomic_arrays(tmp_path,"frame.npz",f)
    p.atomic_arrays(tmp_path,"topology.npz",t)
    f2,t2=p.validate_frame(p.read_arrays(tmp_path,"frame.npz"),p.read_arrays(tmp_path,"topology.npz"))
    assert np.array_equal(f2["positions"],f["positions"]) and np.array_equal(t2["tex0"],t["tex0"])

@pytest.mark.parametrize("change",["nan","index","group","dtype","shape","mode"])
def test_corrupt_frame(change):
    f,t=data()
    if change=="nan":f["positions"][0,0]=np.nan
    elif change=="index":t["indices"][2]=3
    elif change=="group":t["groups"][0,0]=1
    elif change=="dtype":f["positions"]=f["positions"].astype(np.float64)
    elif change=="shape":t["uv"]=np.zeros((3,3),np.float32)
    elif change=="mode":f["modes"][0]=7
    with pytest.raises(ValueError):p.validate_frame(f,t)

def test_reject_object_and_oversized_header(tmp_path):
    np.savez(tmp_path/"frame.npz",positions=np.array([{"bad":True}],dtype=object))
    with pytest.raises(ValueError):p.read_arrays(tmp_path,"frame.npz")
    import io
    buf=io.BytesIO()
    np.lib.format.write_array_header_1_0(buf,{"descr":"<f4","fortran_order":False,"shape":(1000000000000,3)})
    with zipfile.ZipFile(tmp_path/"frame.npz","w") as z:z.writestr("positions.npy",buf.getvalue())
    with pytest.raises(ValueError):p.read_arrays(tmp_path,"frame.npz")

def test_request_encoding():
    req=dict(protocol=1,session_id=uuid.uuid4().hex,request_id=uuid.uuid4().hex,
             base_revision=2,seq=9,op="snapshot",payload={})
    assert p.decode(p.encode(req))==req
    with pytest.raises(ValueError):p.decode(p.encode({**req,"seq":True}))
    with pytest.raises(ValueError):p.decode(p.encode({**req,"session_id":"../x"}))
    with pytest.raises(ValueError):p.encode({**req,"extra":"x"*(p.MAX_MESSAGE+1)})
