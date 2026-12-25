"""Ejecuta funciones autocontenidas de la suite sin requerir el corredor pytest."""
import ast
import tempfile
from pathlib import Path
import sys
root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root),str(root/'character_core/src'),str(root/'multicam_mocap_core/src')]

def select(path,names):
    tree=ast.parse(path.read_text(encoding="utf-8"))
    tree.body=[n for n in tree.body if (isinstance(n,(ast.ImportFrom,ast.Import)) and not
        (isinstance(n,ast.Import) and n.names[0].name=='pytest')) or getattr(n,'name','') in names]
    for n in tree.body:
        if isinstance(n,ast.FunctionDef):n.decorator_list=[]
    ns={'__file__':str(path)}
    exec(compile(tree,str(path),'exec'),ns)
    return ns

if __name__=='__main__':
    if "facial" in sys.argv:
        names=['test_real_morph_skin_gl_roundtrip','test_dense_geometry_preview']
        ns=select(root/'multicam_mocap_core/tests/facial_test_editor.py',names)
        with tempfile.TemporaryDirectory() as d:ns[names[0]](Path(d))
        ns[names[1]]()
    else:
        names=['test_100_events_coalescence_and_final_value','test_changes_during_commit_and_height_resolution','test_conflicts_and_revert']
        ns=select(root/'character_core/tests/test_live_session.py',names)
        for name in names:ns[name]()
        ns=select(root/'character_core/tests/test_live_protocol.py',['data','test_roundtrip'])
        with tempfile.TemporaryDirectory() as d:ns['test_roundtrip'](Path(d))
        print('PASS Character · 3 pruebas de borrador y 1 de protocolo')
