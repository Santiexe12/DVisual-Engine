"""Launch a known local UI using Qt; engine imports happen only after activation."""
import os,sys,runpy
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from qtui import activate
if not activate():raise RuntimeError("Qt no activado en este proceso")
from qtui.binding import BINDING
print("Motor visual:",BINDING,flush=True)
# Keep original arguments and source directories; execute original entrypoint.
args=sys.argv[1:]
if not args:raise SystemExit("Falta entrada")
if args[0]=="-m":
    module=args[1];allowed={"voice_core","npc_drawer.ui","folder_optimizer.ui","asset_core.app","mocap_core.animation.editor.ui","mocap_core.facial.editor.ui","optimization_core.editor.app"}
    if module not in allowed:raise SystemExit("Entrada no registrada")
    sys.argv=[module,*args[2:]];runpy.run_module(module,run_name="__main__",alter_sys=True)
else:
    entry=Path(args[0]).resolve()
    allowed={ROOT/"character_core/dvisual_character.py",ROOT/"multicam_mocap_core/dvisual_motion.py"}
    if entry not in allowed:raise SystemExit("Entrada no registrada")
    sys.path.insert(0,str(entry.parent));sys.argv=[str(entry),*args[1:]];runpy.run_path(str(entry),run_name="__main__")
