"""Hand Landmarker (MediaPipe Tasks): cuadro completo en modo VIDEO y recortes en modo IMAGE."""
from __future__ import annotations

import numpy as np

from .base import HandDetection


class HandsAdapter:
    def __init__(self, model_bytes: bytes, min_confidence: float):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self._mp = mp

        def create(mode, hands):
            return vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=model_bytes), running_mode=mode, num_hands=hands,
                min_hand_detection_confidence=min_confidence, min_hand_presence_confidence=min_confidence,
                min_tracking_confidence=min_confidence))

        # Los recortes cambian de sistema de coordenadas: no pueden compartir el estado temporal.
        self._video = create(vision.RunningMode.VIDEO, 2)
        self._image = create(vision.RunningMode.IMAGE, 2)

    def _convert(self, result, source: str) -> list[HandDetection]:
        return [HandDetection(
            xy=np.array([[p.x, p.y] for p in points], np.float32),
            z=np.array([p.z for p in points], np.float32),
            world=np.array([[p.x, p.y, p.z] for p in world], np.float32),
            label=side[0].category_name, score=float(side[0].score), source=source,
        ) for points, world, side in zip(result.hand_landmarks, result.hand_world_landmarks, result.handedness)]

    def _wrap(self, rgb):
        return self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)

    def detect(self, rgb: np.ndarray, t_ms: int) -> list[HandDetection]:
        return self._convert(self._video.detect_for_video(self._wrap(rgb), t_ms), "full")

    def detect_crop(self, rgb: np.ndarray) -> list[HandDetection]:
        return self._convert(self._image.detect(self._wrap(rgb)), "roi")

    def close(self) -> None:
        self._video.close()
        self._image.close()
