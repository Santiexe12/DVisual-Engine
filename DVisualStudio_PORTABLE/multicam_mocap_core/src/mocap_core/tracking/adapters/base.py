"""Contrato neutral de detecciones. Coordenadas normalizadas [0,1] respecto a la imagen recibida."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class PoseDetection:
    xy: np.ndarray          # [33,2]
    z: np.ndarray           # [33] profundidad relativa del SDK (no métrica)
    world: np.ndarray       # [33,3] world landmarks del modelo, origen propio
    visibility: np.ndarray  # [33]
    presence: np.ndarray    # [33]


@dataclass
class HandDetection:
    xy: np.ndarray          # [21,2]
    z: np.ndarray           # [21]
    world: np.ndarray       # [21,3] origen propio de cada mano
    label: str              # "Left" | "Right" tal como lo entrega el modelo
    score: float            # confianza de lateralidad (no de detección)
    source: str = "full"    # "full" | "roi"
