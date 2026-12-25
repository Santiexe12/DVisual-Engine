"""Patrón ChArUco: definición, archivos PNG/SVG y medida física efectiva."""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from .. import SCHEMA_VERSION
from ..errors import MocapError
from ..paths import atomic_open, read_json, write_json

DICTIONARIES = {name: getattr(cv2.aruco, name) for name in dir(cv2.aruco)
                if name.startswith(("DICT_4X4_", "DICT_5X5_", "DICT_6X6_"))}


def _err(message: str, code: str = "PATTERN_INVALID") -> MocapError:
    return MocapError(code, message, stage="calibration", recoverable=True)


def make(cols: int = 7, rows: int = 5, marker_ratio: float = 0.75, dictionary: str = "DICT_5X5_100",
         square_px: int = 150) -> dict:
    pattern = {"schema_version": SCHEMA_VERSION, "type": "charuco", "cols": cols, "rows": rows,
               "marker_ratio": marker_ratio, "dictionary": dictionary, "square_px": square_px,
               "legacy_pattern": False, "square_length_m": None, "square_measured": False}
    board(pattern, 1.0)
    return pattern


def load(path: str | Path) -> dict:
    pattern = read_json(Path(path))
    if pattern.get("type") != "charuco" or not pattern.get("square_measured") or not pattern.get("square_length_m"):
        if pattern.get("type") == "charuco":
            raise _err("Mida un cuadrado con regla y ejecute `mocap-core pattern measure`: sin medida "
                       "física no hay escala métrica", "PATTERN_NOT_MEASURED")
        raise _err("El archivo no describe un patrón ChArUco")
    board(pattern)
    return pattern


def set_measure(path: str | Path, square_mm: float) -> dict:
    if not 3 <= square_mm <= 500:
        raise _err("La medida del cuadrado debe estar entre 3 y 500 mm")
    pattern = read_json(Path(path))
    pattern.update(square_length_m=square_mm / 1000, square_measured=True)
    write_json(Path(path), pattern)
    return pattern


def board(pattern: dict, square: float | None = None) -> cv2.aruco.CharucoBoard:
    try:
        cols, rows, ratio = pattern["cols"], pattern["rows"], pattern["marker_ratio"]
        dictionary = cv2.aruco.getPredefinedDictionary(DICTIONARIES[pattern["dictionary"]])
        square = square or pattern["square_length_m"]
    except KeyError as exc:
        raise _err(f"Falta o es desconocido: {exc}") from exc
    if not (3 <= cols <= 20 and 3 <= rows <= 20 and 0.4 <= ratio <= 0.9):
        raise _err("Dimensiones fuera de rango (3..20 cuadros, marker_ratio 0.4..0.9)")
    if cols * rows // 2 > dictionary.bytesList.shape[0]:
        raise _err("El diccionario no tiene marcadores suficientes")
    result = cv2.aruco.CharucoBoard((cols, rows), square, square * ratio, dictionary)
    result.setLegacyPattern(bool(pattern.get("legacy_pattern")))
    return result


def render(pattern: dict) -> np.ndarray:
    px = pattern["square_px"]
    return board(pattern, 1.0).generateImage(((pattern["cols"] + 1) * px, (pattern["rows"] + 1) * px), None, px // 2, 1)


def write_files(pattern: dict, folder: str | Path, nominal_square_mm: float = 30.0) -> dict:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ok, png = cv2.imencode(".png", render(pattern))
    with atomic_open(folder / "pattern.png", "wb") as fh:
        fh.write(png.tobytes())
    with atomic_open(folder / "pattern.svg") as fh:
        fh.write(_svg(pattern, nominal_square_mm))
    write_json(folder / "pattern.json", pattern)
    return {"folder": str(folder), "files": ["pattern.png", "pattern.svg", "pattern.json"],
            "next": "Muestre o imprima el patrón, mida un cuadrado y ejecute `pattern measure`"}


def _svg(pattern: dict, mm: float) -> str:
    cols, rows, ratio = pattern["cols"], pattern["rows"], pattern["marker_ratio"]
    brd = board(pattern, 1.0)
    dictionary = brd.getDictionary()
    bits = dictionary.markerSize + 2
    corners = {tuple(np.floor(np.asarray(p)[0, :2]).astype(int)): int(i)
               for p, i in zip(brd.getObjPoints(), brd.getIds().ravel())}
    cells = []
    for r in range(rows):
        for c in range(cols):
            if (c, r) not in corners:
                cells.append(f'<rect x="{c + .5}" y="{r + .5}" width="1" height="1"/>')
                continue
            image = cv2.aruco.generateImageMarker(dictionary, corners[c, r], bits)
            size, start = ratio / bits, (1 - ratio) / 2
            for y, x in np.argwhere(image == 0):
                cells.append(f'<rect x="{c + .5 + start + x * size:.5f}" y="{r + .5 + start + y * size:.5f}" '
                             f'width="{size:.5f}" height="{size:.5f}"/>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{(cols + 1) * mm}mm" height="{(rows + 1) * mm}mm" '
            f'viewBox="0 0 {cols + 1} {rows + 1}" shape-rendering="crispEdges">'
            f'<rect width="100%" height="100%" fill="#fff"/>{"".join(cells)}</svg>\n')
