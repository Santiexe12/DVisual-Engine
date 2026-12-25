from pathlib import Path
import subprocess,sys,os
root=Path.cwd()
for folder,modules in [('multicam_mocap_core','mocap_core.animation.editor.viewport,mocap_core.facial.editor.views'),('character_core','character_core.live.viewport'),('optimization_core','optimization_core.editor.view'),('npc_drawer','npc_drawer.ui.app')]:
 path=root/folder/'src'
 subprocess.run([sys.executable,'-I','-B','-c',f'import sys;sys.path.insert(0,{str(path)!r});import {modules}'],cwd=path,check=True)
 print("PASS",folder)
