"""Conecta el editor de audio con copia de seguridad."""
from datetime import datetime
from pathlib import Path
import os
import sys
from tempfile import NamedTemporaryFile

from parches import plan


def install(project: Path) -> str:
    project = project.resolve()
    if project.name != "project.godot" or not project.is_file():
        raise ValueError("Selecciona project.godot de Zombodiac.")
    root = project.parent
    changes, skipped = plan(root)
    for path in changes:
        if path.resolve()!=path:raise ValueError("Ruta enlazada. Se canceló la operación.")
    note = (" Eventos no reconocidos (no se modificaron): " + ", ".join(skipped)) if skipped else ""
    if not changes:
        return "El menú ya está conectado." + note

    backup = root / datetime.now().strftime("respaldo_audio_combate_%Y%m%d_%H%M%S_%f")
    backup.mkdir()
    (backup / ".gdignore").touch()
    for path, (before, _) in changes.items():
        if before is not None:
            destination = backup / path.relative_to(root)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(before)
    written = []
    try:
        for path, (before, after) in changes.items():
            if (path.read_bytes() if path.exists() else None)!=before:raise OSError("El proyecto cambió durante el guardado")
            write_atomic(path, after)
            written.append((path, before))
    except OSError:
        for path, before in reversed(written):
            if before is None:
                path.unlink(missing_ok=True)
            else:
                write_atomic(path, before)
        raise
    return f"Menú conectado. Respaldo en {backup.name}." + note


def write_atomic(path: Path, data: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.close()
            if path.exists():
                os.chmod(temporary, path.stat().st_mode & 0o777)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def main() -> None:
    if len(sys.argv) > 1:
        try:
            print(install(Path(sys.argv[1])))
        except (OSError, ValueError) as error:
            raise SystemExit(str(error)) from error
        return
    from tkinter import Tk, filedialog, messagebox

    window = Tk()
    window.withdraw()
    filename = filedialog.askopenfilename(title="Selecciona project.godot",
                                          filetypes=[("Proyecto Godot", "project.godot")])
    if filename:
        try:
            messagebox.showinfo("Zombodiac", install(Path(filename)))
        except (OSError, ValueError) as error:
            messagebox.showerror("Instalación cancelada", str(error))
    window.destroy()


if __name__ == "__main__":
    main()
