"""Developer build: regenerate the three private Windows launchers from source."""
import subprocess, sys
from pathlib import Path

def main():
    app=Path(__file__).resolve().parents[1]/"DVisualStudio_PORTABLE"
    desk=app/"desktop"
    for name,script in (("DVisualStudio.exe","bootstrap.ps1"),("DVisualStudio_Clasico.exe","bootstrap_classic.ps1"),("Activar_Qt.exe","bootstrap.ps1")):
        # Source equivalent of Alpha 0.25. Activar_Qt is an alias to normal Qt launch.
        subprocess.run([sys.executable,str(desk/"make_exe.py"),str(desk/script),str(app/name),str(desk/"DVisual.ico")],check=True)
        print(name)
if __name__=="__main__":main()
