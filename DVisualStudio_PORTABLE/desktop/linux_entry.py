"""Entry invoked only by the Linux native launcher; no global Python imports."""
from __future__ import annotations
import os
from pathlib import Path
import runpy
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

def main():
    assert sys.platform.startswith("linux")
    from bundled_runtime import active,python
    if not active() or Path(sys.executable).resolve()!=python().resolve():
        raise RuntimeError("Entorno privado Linux no encontrado. Reinstala DVisual Engine.")
    if sys.argv[1:2]==["--check"]:
        sys.argv=[str(ROOT/"release_check.py"),*sys.argv[2:]]
        runpy.run_path(sys.argv[0],run_name="__main__")
        return
    if sys.argv[1:2]==["--classic"]:os.environ["DV_UI_ENGINE"]="classic"
    elif sys.argv[1:2]==["--diagnostic"]:os.environ["DV_OPEN_DIAGNOSTIC"]="1"
    elif len(sys.argv)>1:raise SystemExit("Opción no reconocida")
    sys.argv=[str(ROOT/"desktop_manager.py")]
    runpy.run_path(sys.argv[0],run_name="__main__")

if __name__=="__main__":main()
