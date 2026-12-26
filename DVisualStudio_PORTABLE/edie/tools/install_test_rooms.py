"""Añade las salas de previsualización al Mundo Test de Zombodiac."""
from pathlib import Path
import re
import sys
from tkinter import Tk, filedialog, messagebox

from hud_install import install, write


def patch_tester(text):
    marker = "res://scripts/tester_preview_rooms.gd"
    if marker in text:
        return text
    anchors = list(re.finditer(r"(?m)^\t_build_pads\(\)[ \t]*$", text))
    if len(anchors) != 1 or not all(f"func {name}(" in text for name in ("_pad", "_box", "_sign", "_hurt", "_heal")):
        raise ValueError("No se encontraron los puntos de integración del Mundo Test en tester_level.gd.")
    index = anchors[0].end()
    return text[:index] + f'\n\tadd_child(preload("{marker}").new())' + text[index:]


def patch_survival(text):
    marker = "var test_hud_preview := false"
    if marker in text:
        return text
    header = "func _process(delta: float) -> void:"
    hud = "_hud.visible = _hud_visible and active() and not _showing"
    banner = "_banner.visible = _hud_visible and active() and not _showing"
    if not all(snippet in text for snippet in (header, hud, banner)):
        raise ValueError("No se encontraron los controles de visibilidad en survival.gd.")
    text = text.replace(header, marker + "\n\n\n" + header, 1)
    text = text.replace(hud, hud.replace("active()", "(active() or test_hud_preview)"), 1)
    text = text.replace(banner, banner.replace("active()", "(active() or test_hud_preview)"), 1)
    text = text.replace("\t_combo_box.visible = _hud.visible and combo > 0", """
	if test_hud_preview and not running and not get_tree().paused:
		_event_time = maxf(_event_time - delta, 0.0)
	_combo_box.visible = _hud.visible and combo > 0""".rstrip(), 1)
    return text


def install_rooms(project):
    scripts = project / "scripts"
    tester = scripts / "tester_level.gd"
    survival = scripts / "survival.gd"
    revisions = (
        (tester, patch_tester(tester.read_text(encoding="utf-8-sig"))),
        (survival, patch_survival(survival.read_text(encoding="utf-8-sig"))),
    )
    install(project)
    payload = Path(__file__).resolve().parents[1] / "scripts" / "tester_preview_rooms.gd"
    for file in [payload,payload.with_name("round_presentation.gd")]:
        if not (scripts/file.name).exists():write(scripts/file.name,file.read_bytes())
    (project / "assets/mundo_test").mkdir(parents=True, exist_ok=True)
    for path, updated in revisions:
        original = path.read_bytes()
        revised = updated.encode("utf-8")
        if original == revised:
            continue
        backup = path.with_suffix(".gd.before-test-rooms.bak")
        if not backup.exists():
            write(backup, original)
        write(path, revised)


def main():
    if len(sys.argv) > 1:
        install_rooms(Path(sys.argv[1]))
        print("Salas del Mundo Test instaladas.")
        return
    root = Tk()
    root.withdraw()
    try:
        path = filedialog.askopenfilename(title="Selecciona el project.godot de Zombodiac",
                                          filetypes=[("Proyecto de Godot", "project.godot")])
        if path:
            install_rooms(Path(path).parent)
            messagebox.showinfo("Mundo Test", "Salas instaladas. Abre Godot y entra al Mundo Test.")
    except (OSError, ValueError) as error:
        messagebox.showerror("Mundo Test", str(error))
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
