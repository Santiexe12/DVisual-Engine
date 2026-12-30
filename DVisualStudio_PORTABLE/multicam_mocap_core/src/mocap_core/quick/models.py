# SPDX-License-Identifier: GPL-3.0-or-later
"""One local cache for Motion, Facial and Face Map. No network at import."""

import hashlib
from pathlib import Path
import tempfile
from urllib.request import urlopen
from ..tracking import models
from ..facial import detector
from ..paths import write_json, read_json

FACE_SHA = "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff"
SHA = {
    "pose": "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
    "hands": "fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    "face": FACE_SHA,
}
TERMS = "https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker"
QUESTION = (
    "¿Descargar los detectores que faltan desde Google MediaPipe y guardarlos en este equipo? "
    "Solo se descargan modelos. Las imágenes se procesan localmente. "
    "Revisa las condiciones del modelo antes de aceptar.\n" + TERMS
)
ALL = ("pose", "hands", "face")
PAIR = ("hands", "face")


def outputs():
    path = Path.home() / "DVisual" / "Mocap"
    path.mkdir(parents=True, exist_ok=True)
    return path


def face_dir():
    root = models.model_dir()
    try:
        return Path(read_json(root / "facial-location.json")["directory"])
    except Exception:
        return root / "face"


def remember(folder):
    folder = Path(folder).resolve()
    detector.verify_model(folder)
    write_json(models.model_dir() / "facial-location.json", {"directory": str(folder)})
    return str(folder)


def ready(kind):
    try:
        if kind == "face":
            detector.verify_model(face_dir())
        else:
            models.resolve(models.model_dir(), kind)
        return True
    except Exception:
        return False


def missing(kinds):
    return [kind for kind in kinds if not ready(kind)]


def fetch_bytes(url, cancelled):
    result = bytearray()
    with urlopen(url, timeout=20) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Descarga insegura")
        while True:
            if cancelled():
                raise InterruptedError("Cancelado")
            block = response.read(262144)
            if not block:
                break
            result.extend(block)
            if len(result) > 48 * 1024**2:
                raise ValueError("Descarga demasiado grande")
    return bytes(result)


def ensure(kinds=ALL, allowed=False, cancelled=lambda: False, status=lambda s: None):
    root = models.model_dir()
    root.mkdir(parents=True, exist_ok=True)
    for kind in missing(kinds):
        if not allowed:
            raise RuntimeError("Autoriza la descarga inicial de los detectores.")
        if cancelled():
            raise InterruptedError("Cancelado")
        label = {"pose": "cuerpo", "hands": "manos", "face": "rostro"}[kind]
        status("Preparando detector de " + label + "…")
        variant = "lite" if kind == "pose" else "full"
        url = (
            detector.OFFICIAL_MODEL
            if kind == "face"
            else models.OFFICIAL[kind, variant]
        )
        try:
            data = fetch_bytes(url, cancelled)
            if hashlib.sha256(data).hexdigest() != SHA[kind]:
                raise ValueError(
                    "La versión del detector no coincide con la verificada."
                )
            if kind == "face":
                with tempfile.TemporaryDirectory(dir=root) as tmp:
                    task = Path(tmp) / "face_landmarker.task"
                    task.write_bytes(data)
                    location = root / "face"
                    detector.install_model(
                        task,
                        location,
                        provenance=url,
                        license_note=TERMS,
                        expected_sha256=FACE_SHA,
                    )
                    remember(location)
            else:
                models._register(
                    root,
                    kind,
                    data,
                    source="official-task",
                    variant=variant,
                    url=url,
                    license="Google MediaPipe, ver ficha del modelo",
                    handedness_verified=False,
                )
            if not ready(kind):
                raise ValueError("Registro incompleto")
        except InterruptedError:
            raise
        except Exception as e:
            raise RuntimeError(
                f"No se pudo preparar {label}. Revisa tu conexión y vuelve a intentar. {e}"
            ) from e
    return face_dir()
