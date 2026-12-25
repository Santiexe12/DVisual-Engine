"""Pose Landmarker (MediaPipe Tasks, modo VIDEO)."""
from __future__ import annotations

import numpy as np

from .base import PoseDetection


class PoseAdapter:
    def __init__(self, model_bytes: bytes, max_candidates: int, min_confidence: float):
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions, vision
        self._mp = mp
        self._task = vision.PoseLandmarker.create_from_options(vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model_bytes), running_mode=vision.RunningMode.VIDEO,
            num_poses=max_candidates, min_pose_detection_confidence=min_confidence,
            min_pose_presence_confidence=min_confidence, min_tracking_confidence=min_confidence))

    def detect(self, rgb: np.ndarray, t_ms: int) -> list[PoseDetection]:
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        result = self._task.detect_for_video(image, t_ms)
        return [PoseDetection(
            xy=np.array([[p.x, p.y] for p in image_points], np.float32),
            z=np.array([p.z for p in image_points], np.float32),
            world=np.array([[p.x, p.y, p.z] for p in world], np.float32),
            visibility=np.array([np.nan if p.visibility is None else p.visibility for p in image_points], np.float32),
            presence=np.array([np.nan if p.presence is None else p.presence for p in image_points], np.float32),
        ) for image_points, world in zip(result.pose_landmarks, result.pose_world_landmarks)]

    def close(self) -> None:
        self._task.close()
