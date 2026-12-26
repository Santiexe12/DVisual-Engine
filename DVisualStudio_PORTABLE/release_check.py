"""Bounded offline acceptance probes. Never open projects, cameras or model caches."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import wave

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
STARTUP = ("interpreter", "qt", "tk", "numeric", "media", "shell")
STUDIOS = ("character", "motion", "animation", "facial", "optimization",
           "asset", "folder_optimizer", "npc", "voice")
LABELS = {
    "interpreter": "Intérprete privado x64", "qt": "Qt: ventana y pintura",
    "tk": "Tk: modo de recuperación", "numeric": "NumPy y Pillow",
    "media": "FFmpeg y FFprobe: conversión real",
    "shell": "Windows: identidad, icono y acceso directo",
    "tracking": "OpenCV y MediaPipe: importación", "torch": "PyTorch CPU y Pocket TTS",
    "fluid": "Workspace: filtros, temas, animaciones y navegación",
}

def environment(sandbox):
    remove = {"PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONUSERBASE", "PYTHONIOENCODING",
              "TCL_LIBRARY", "TK_LIBRARY", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
              "QT_QPA_PLATFORM", "QML2_IMPORT_PATH", "QML_IMPORT_PATH", "QT_STYLE_OVERRIDE",
              "QT_DEBUG_PLUGINS", "DV_UI_ENGINE", "DV_HUD_CAPTURES", "DV_GUIDED_UI"}
    env = {k: v for k, v in os.environ.items() if k.upper() not in remove}
    if os.name == "nt":
        root = ROOT / "runtime"
        system = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        env["PATH"] = os.pathsep.join(str(p) for p in
            (root / "media/bin", root, root / "DLLs", root / "Lib/site-packages/PySide6",
             system / "System32", system))
    if sys.platform.startswith("linux") and (ROOT/"runtime/BUNDLE.json").is_file():
        env["PATH"]=os.pathsep.join((str(ROOT/"runtime/media/bin"),str(ROOT/"runtime/bin"),env.get("PATH","")))
    env.update(LOCALAPPDATA=str(sandbox), APPDATA=str(sandbox), HOME=str(sandbox),
               USERPROFILE=str(sandbox), XDG_CACHE_HOME=str(sandbox),
               HF_HOME=str(sandbox / "hf"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
               QT_QPA_PLATFORM="windows" if os.name == "nt" else "offscreen",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               PYTHONIOENCODING="utf-8:backslashreplace")
    return env

def probe(key, folder):
    if key == "interpreter":
        if os.name == "nt":
            assert Path(sys.base_prefix).resolve() == (ROOT / "runtime").resolve(), sys.base_prefix
            assert sys.version_info[:2] == (3, 11)
            assert struct.calcsize("P") == 8 and sys.flags.isolated
        elif sys.platform.startswith("linux") and (ROOT/"runtime/BUNDLE.json").is_file():
            assert Path(sys.base_prefix).resolve() == (ROOT/"runtime").resolve(),sys.base_prefix
            assert sys.version_info[:2]==(3,11) and struct.calcsize("P")==8 and sys.flags.isolated
        print(sys.version.split()[0], struct.calcsize("P") * 8, "bits", sys.platform)
    elif key == "qt":
        from PySide6 import __version__
        from PySide6.QtGui import QPixmap, QPainter, QColor
        from PySide6.QtWidgets import QApplication, QWidget
        app = QApplication([])
        window = QWidget()
        assert int(window.winId()) != 0
        if os.name == "nt":
            assert app.platformName() == "windows"
        pix = QPixmap(20, 20)
        pix.fill(QColor("#345678"))
        painter = QPainter(pix)
        painter.fillRect(0, 0, 10, 10, QColor("#00ff00"))
        painter.end()
        assert pix.toImage().pixelColor(3, 3).name() == "#00ff00"
        window.close()
        print(__version__, app.platformName())
    elif key == "tk":
        import tkinter as tk
        root = tk.Tk()
        try:
            root.withdraw()
            tk.Label(root, text="DVisual").pack()
            root.update()
            print(root.tk.call("info", "patchlevel"))
        finally:
            root.destroy()
    elif key == "numeric":
        import numpy as np
        from PIL import Image
        assert int(np.arange(100).sum()) == 4950
        img = folder / "prueba.png"
        Image.new("RGB", (8, 8), (30, 60, 90)).save(img)
        with Image.open(img) as im:
            assert im.getpixel((2, 2)) == (30, 60, 90)
        print(np.__version__, Image.__version__)
    elif key == "media":
        def tool(name):
            p = ROOT / "runtime/media/bin" / (name + ".exe") if os.name == "nt" else ROOT/"runtime/media/bin"/name if (ROOT/"runtime/BUNDLE.json").is_file() else shutil.which(name)
            assert p and Path(p).is_file(), name
            return str(p)
        source, target = folder / "prueba.wav", folder / "prueba.flac"
        with wave.open(str(source), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            f.writeframes(b"\x00\x00" * 8000)
        subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(source), str(target)],
                       check=True, timeout=30, creationflags=FLAGS)
        data = json.loads(subprocess.check_output([tool("ffprobe"), "-v", "error", "-show_streams",
                                                   "-of", "json", str(target)], timeout=20, creationflags=FLAGS))
        st = data["streams"][0]
        assert st["codec_name"] == "flac" and st["sample_rate"] == "8000" and abs(float(st["duration"])-1) < .01
        print("WAV → FLAC, 8 kHz, 1 s")
    elif key == "shell":
        if sys.platform.startswith("linux"):
            desktop=ROOT/"desktop/io.dvisual.Studio.desktop"
            assert os.access(ROOT/"DVisualStudio",os.X_OK) and desktop.is_file()
            text=desktop.read_text(encoding="utf8")
            assert all(line in text.splitlines() for line in ("Exec=/usr/bin/dvisual-studio","Terminal=false","Icon=io.dvisual.Studio","Type=Application"))
            from PySide6.QtWidgets import QApplication
            app=QApplication([]);app.setDesktopFileName("io.dvisual.Studio")
            assert app.desktopFileName()=="io.dvisual.Studio"
            print("Lanzador ELF, archivo .desktop y desktopFileName Qt verificados")
            return
        from desktop.win_identity import (APP_ID, set_process_identity, process_identity,
            bind_window, verify_window, verify_display_resource, create_shortcut, verify_shortcut)
        from PySide6.QtWidgets import QApplication, QWidget
        set_process_identity()
        assert process_identity() == APP_ID
        verify_display_resource(ROOT)
        app = QApplication([])
        window = QWidget()
        try:
            hwnd = int(window.winId())
            bind_window(hwnd, ROOT, verify=True)
            verify_window(hwnd, ROOT)
            shortcut = folder / "DVisual Engine prueba á.lnk"
            create_shortcut(shortcut, ROOT)
            verify_shortcut(shortcut, ROOT)
            print("AppUserModelID, propiedades HWND, recurso de nombre y acceso directo .lnk: correctos")
        finally:
            window.close()
    elif key == "tracking":
        import cv2, mediapipe, cv2_enumerate_cameras
        print(cv2.__version__, mediapipe.__version__)
    elif key == "torch":
        import torch, pocket_tts
        from importlib.metadata import version
        assert torch.version.cuda is None and version("pocket-tts") == "4.0.1"
        torch.set_num_threads(2)
        assert torch.arange(5).sum().item() == 10
        print(torch.__version__, version("pocket-tts"))
    else:
        raise ValueError(key)

def run(mode="startup", progress=lambda *_: None, cancel=lambda: False):
    checks = list(STARTUP)
    if mode == "full":
        checks += ["tracking", "torch", "fluid", *STUDIOS]
    rows = []
    linux_bundle=sys.platform.startswith("linux") and (ROOT/"runtime/BUNDLE.json").is_file()
    exe = ROOT / "runtime/python.exe" if os.name == "nt" else ROOT/"runtime/bin/python3.11" if linux_bundle else Path(sys.executable)
    with tempfile.TemporaryDirectory(prefix="dv-check-") as tmp:
        folder = Path(tmp)
        env = environment(folder)
        for i, key in enumerate(checks):
            if cancel():
                raise InterruptedError("Comprobación cancelada")
            started = time.monotonic()
            label = LABELS.get(key, "Estudio: " + key)
            if key == "interpreter" and os.name != "nt":
                label = "Intérprete privado Linux x64" if linux_bundle else "Intérprete local de pruebas (no Windows)"
            if key=="shell" and linux_bundle:label="Linux: lanzador e identidad de escritorio"
            status, detail = "PASS", ""
            if key == "shell" and os.name != "nt" and not linux_bundle:
                status, detail = "SKIP", "Requiere Windows nativo y su Shell COM."
            elif key == "tk" and os.name != "nt" and not os.environ.get("DISPLAY"):
                status, detail = "SKIP", "No hay pantalla Tk nativa en este entorno."
            else:
                args = [str(exe), "-I", "-X", "utf8", "-B"]
                if os.name != "nt" and not linux_bundle:
                    # Developer/test environments can use an explicit dependency path.
                    args = [str(exe), "-X", "utf8", "-B"]
                    env["PYTHONPATH"] = os.environ.get("PYTHONPATH", "")
                if key in STUDIOS:
                    args += [str(ROOT / "workspace/tests/check_hud_015.py"), key]
                elif key == "fluid":
                    args += [str(ROOT / "workspace/tests/check_fluid_021.py"), "Ligero"]
                else:
                    args += [str(Path(__file__).resolve()), "--probe", key, "--temp", str(folder)]
                timeout = 150 if key == "torch" else 75 if key in STUDIOS or key in ("fluid", "tracking") else 45
                try:
                    with tempfile.TemporaryFile() as log:
                        p = subprocess.Popen(args, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT,
                                             creationflags=FLAGS)
                        try:
                            while p.poll() is None:
                                if cancel():
                                    raise InterruptedError("Comprobación cancelada")
                                if time.monotonic() - started > timeout:
                                    raise TimeoutError(f"Tiempo límite: {timeout} s")
                                time.sleep(.1)
                            log.seek(0)
                            detail = log.read(16384).decode("utf-8", "replace").strip()
                            if p.returncode:
                                status = "FAIL"
                                detail = f"Código {p.returncode}\n" + detail
                        finally:
                            if p.poll() is None:
                                p.kill()
                                p.wait()
                except InterruptedError:
                    raise
                except (OSError, TimeoutError) as exc:
                    status, detail = "FAIL", str(exc)
            rows.append(dict(id=key, label=label, status=status, detail=detail, seconds=round(time.monotonic()-started, 2)))
            progress(i+1, len(checks))
    return dict(schema=1, platform=sys.platform, native_windows=os.name=="nt",
                mode=mode, checks=rows, success=all(r["status"]=="PASS" for r in rows),
                not_covered=["Cámaras, micrófono y audio físico", "GPU/driver y consumo en PC de 4 GB",
                             "Blender, Godot y modelos de IA externos", "Anclaje visual y menú contextual de Explorer" if os.name=="nt" else "Integración visual en escritorios Cinnamon/GNOME"])

def save(report, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)

def diagnostic(manager, cancel, progress):
    from workspace.project_hub.diagnostics import result
    from datetime import datetime
    report = run("full", progress, cancel)
    path = manager.LOG / ("publicacion-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    save(report, path)
    rows = [result(r["id"], {"PASS":"READY","FAIL":"BLOCKED","SKIP":"NOT_RUN"}[r["status"]],
                   r["status"], r["label"], "Revisar el registro; reparar si fallan componentes." if r["status"]=="FAIL" else "",
                   {"seconds":r["seconds"],"native_windows":report["native_windows"]},
                   f'{r["seconds"]} s · {r["detail"][-1200:]}', "release") for r in report["checks"]]
    rows.append(result("scope","NOT_RUN","HARDWARE_PENDING","Comprobaciones externas no ejecutadas",
                       "Validar manualmente los dispositivos y motores que utilices.",
                       {"native_windows":report["native_windows"]}, "; ".join(report["not_covered"])+" · "+str(path), "release"))
    return rows

if __name__ == "__main__":
    # -I ignores PYTHONUTF8/PYTHONIOENCODING. The installer and every
    # child use -X utf8; this also protects direct CLI invocation where
    # Windows redirects output to an ANSI-code-page file or pipe.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("startup","full"), default="startup")
    parser.add_argument("--report")
    parser.add_argument("--probe")
    parser.add_argument("--temp", type=Path)
    args = parser.parse_args()
    if args.probe:
        probe(args.probe, args.temp)
    else:
        report = run(args.mode)
        if args.report:
            save(report, args.report)
        print(json.dumps(report, ensure_ascii=True))
        sys.exit(0 if report["success"] else 1)
