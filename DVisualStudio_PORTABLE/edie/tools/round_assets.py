"""Archivos y enlace con el anuncio de ola de Zombodiac."""
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
import re
import shutil

from PIL import Image

from hud_install import write

POSTERS = Path("assets/ui/rondas")
VOICES = Path("audio/voces/locutor")
ART_TYPES = (".tres", ".png", ".webp", ".svg")
AUDIO_TYPES = (".ogg", ".wav", ".mp3")
PREFIX = re.compile(r"round-(\d+)$")
BASE_ANNOUNCE = 'func announce(title: String, subtitle := "", color := UiStyle.GOLD, hold := 2.2) -> void:'
BASE_WAVE = '\tSurvival.announce("¡JEFE DEL SECTOR!" if boss_wave else "OLA %d/%d" % [_arena_wave, _waves_needed()], " · ".join(parts), RED if boss_wave else GOLD, 2.0)'


def stem(number: int) -> str:
    return f"round-{number:02d}"


def first_file(folder, name, extensions):
    return next((folder / (name + ext) for ext in extensions if (folder / (name + ext)).is_file()), None)


def round_numbers(project):
    numbers = set()
    for relative, extensions in ((POSTERS, ART_TYPES), (VOICES, AUDIO_TYPES)):
        folder = project / relative
        if folder.is_dir():
            for path in folder.iterdir():
                match = PREFIX.fullmatch(path.stem)
                if path.is_file() and path.suffix in extensions and match and int(match[1]) > 0:
                    numbers.add(int(match[1]))
    return sorted(numbers)


def surface_rounds(project):
    """Replica el filtro y el conteo del recorrido cuando reconoce sus constantes."""
    try:
        surface = (project / "scripts/surface.gd").read_text(encoding="utf-8-sig")
        waves = (project / "scripts/waves.gd").read_text(encoding="utf-8-sig")
        plazas = re.search(r"const PLAZAS[^\n]*= \[([^\]]+)\]", surface)
        if not plazas or "surface.causeway_count() - BOSS_ZONE" not in waves:
            return {}
        constants = re.compile(r"(?m)^const (\w+) := (\d+(?:\.\d+)?)\b")
        surface_values = dict(constants.findall(surface))
        wave_values = dict(constants.findall(waves))
        limit = int(float(surface_values["SURVIVAL_LENGTH"]) / float(surface_values["STEP"])) + 1 - int(wave_values["BOSS_ZONE"])
        per_sector = int(wave_values["ARENAS_PER_SECTOR"])
        per_arena = int(wave_values["ARENA_WAVES"])
        arenas = [int(end) for end in re.findall(r'"to":\s*(\d+)', plazas[1]) if int(end) < limit]
        if per_sector <= 0 or per_arena <= 0:
            return {}
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        return {}
    found = {}
    for i, _ in enumerate(arenas):
        boss = (i + 1) % per_sector == 0 or i == len(arenas) - 1
        for local in range(1, 2 if boss else per_arena + 1):
            found[len(found) + 1] = f"Superficie · Sector {i // per_sector + 1} · " + (
                "Jefe" if boss else f"Arena {i % per_sector + 1} · Ola {local}/{per_arena}"
            )
    return found


def patch_survival(source):
    if 'round_key := ""' in source:
        return source
    if source.count(BASE_ANNOUNCE) != 1 or not all(name in source for name in ("_banner_title", "_banner.add_child")):
        raise ValueError("No encontré el anuncio de ronda compatible en survival.gd.")
    replacement = '''var _round_art: TextureRect

func announce(title: String, subtitle := "", color := UiStyle.GOLD, hold := 2.2, round_key := "") -> void:
	if _round_art == null and not round_key.is_empty():
		_round_art = TextureRect.new()
		_round_art.custom_minimum_size.y = 78
		_round_art.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		_round_art.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		_round_art.mouse_filter = Control.MOUSE_FILTER_IGNORE
		_banner.add_child(_round_art)
		_banner.move_child(_round_art, 0)
	if _round_art:
		_round_art.texture = preload("res://scripts/round_presentation.gd").texture_for(round_key)
		_round_art.visible = _round_art.texture != null
		_banner_title.visible = not _round_art.visible'''
    return source.replace(BASE_ANNOUNCE, replacement, 1)


def patch_waves(source):
    call = '''	preload("res://scripts/round_presentation.gd").present(self, wave,
		"¡JEFE DEL SECTOR!" if boss_wave else "RONDA %d" % wave,
		("JEFE DEL SECTOR" if boss_wave else "ARENA · OLA %d/%d" % [_arena_wave, _waves_needed()]) +\n\t\t(" · " + " · ".join(parts) if not parts.is_empty() else ""), RED if boss_wave else GOLD, _ruleta)'''
    if call in source:
        return source
    if source.count(BASE_WAVE) == 1:
        return source.replace(BASE_WAVE, call, 1)
    # El instalador de Asedio ya vincula los archivos, pero los muestra durante el giro.
    legacy = re.compile(r'^\tvar round_key := "round-%02d" % wave\n'
                        r'\tvar siege := get_tree\(\).get_first_node_in_group\("siege_events"\)\n'
                        r'\tif siege:\n\t\tsiege.say\(round_key, 3, "round"\)\n'
                        r'\tSurvival\.announce\([^\n]*, round_key\)$', re.M)
    if len(legacy.findall(source)) == 1:
        return legacy.sub(lambda _: call, source, count=1)
    raise ValueError("No encontré un anuncio de ronda compatible en waves.gd.")


def install_rounds(project):
    from transaction import install
    return install(project,"round_editor")

def link_scripts(project):
    scripts = project / "scripts"
    plan = []
    for name, patch in (("survival.gd", patch_survival), ("waves.gd", patch_waves)):
        path = scripts / name
        before = path.read_bytes()
        after = patch(before.decode("utf-8-sig")).encode("utf-8")
        if after != before:
            plan.append((path, before, after))
    package = Path(__file__).resolve().parents[1]
    runtime = "round_presentation.gd"
    if not (scripts/runtime).exists():write(scripts / runtime, (package / "scripts" / runtime).read_bytes())
    preview = scripts / "tester_preview_rooms.gd"
    if preview.is_file() and "func _change_round(" in preview.read_text(encoding="utf-8-sig"):
        # Actualiza solo el límite de rondas. Conserva las personalizaciones de la sala.
        current = preview.read_text(encoding="utf-8-sig")
        edit = current.replace("clampi(_round + step, 1, 33)", "maxi(_round + step, 1)")
        if edit != current:
            write(preview, edit.encode("utf-8"))
    for path, before, after in plan:
        backup = path.with_suffix(".gd.before-round-editor.bak")
        if not backup.exists():
            write(backup, before)
        write(path, after)


def import_poster(project, number, origin):
    folder = project / POSTERS
    name = stem(number)
    with Image.open(origin) as image:
        if image.format != "GIF" or image.n_frames <= 1:
            from io import BytesIO
            content = BytesIO()
            image.convert("RGBA").save(content, format="PNG")
            from storage import snapshot
            snapshot(folder / (name + ".png"))
            write(folder / (name + ".png"), content.getvalue())
            # A previously assigned animation takes precedence over PNG.
            animated = folder / (name + ".tres")
            if animated.exists():
                animated.replace(animated.with_name(f"{name}-{uuid4().hex[:8]}.tres.bak"))
            return
        if image.n_frames > 256:
            raise ValueError("El cartel puede tener hasta 256 cuadros.")
        folder.mkdir(parents=True, exist_ok=True)
        frames = f"{name}-{uuid4().hex[:8]}"
        with TemporaryDirectory(dir=folder) as work:
            staged = Path(work) / frames
            staged.mkdir()
            header = [f'[gd_resource type="AnimatedTexture" load_steps={image.n_frames + 1} format=3]']
            props = ["[resource]", f"frames = {image.n_frames}", "speed_scale = 1.0"]
            for index in range(image.n_frames):
                image.seek(index)
                file = f"{index:03}.png"
                image.convert("RGBA").save(staged / file)
                resource = f"{POSTERS.as_posix()}/{frames}/{file}"
                header.append(f'[ext_resource type="Texture2D" path="res://{resource}" id="{index+1}"]')
                duration = max(0.02, image.info.get("duration", 100) / 1000)
                props.extend([f'frame_{index}/texture = ExtResource("{index+1}")',
                              f'frame_{index}/duration = {duration}'])
            staged.rename(folder / frames)
        try:
            from storage import snapshot
            snapshot(folder / (name + ".tres"))
            write(folder / (name + ".tres"), ("\n".join(header + [""] + props) + "\n").encode("utf-8"))
        except OSError:
            shutil.rmtree(folder / frames)
            raise


def import_voice(project, number, origin):
    extension = origin.suffix.lower()
    if extension not in AUDIO_TYPES:
        raise ValueError("Elige un audio OGG, WAV o MP3.")
    folder = project / VOICES
    name = stem(number)
    destination = folder / (name + extension)
    data = origin.read_bytes()
    from storage import snapshot
    snapshot(destination)
    write(destination, data)
    for ext in AUDIO_TYPES:
        old = folder / (name + ext)
        if old != destination and old.is_file():
            old.replace(old.with_name(f"{name}-{uuid4().hex[:8]}{ext}.bak"))
