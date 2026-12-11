"""Face detection module (document section 3.2: MTCNN, with an OpenCV fallback)."""
from __future__ import annotations

import logging
import os
from typing import Protocol

import cv2
import numpy as np

from apps.core.contracts import BoundingBox, EngineUnavailable

logger = logging.getLogger(__name__)


class FaceDetector(Protocol):
    name: str

    def detect(self, image_bgr: np.ndarray) -> list[BoundingBox]: ...


class HaarFaceDetector:
    """OpenCV Haar cascade: CPU-light fallback when MTCNN/TensorFlow is not installed."""

    name = "opencv-haar"

    def __init__(self, min_size: int = 40, scale_factor: float = 1.1, min_neighbors: int = 5):
        if not hasattr(cv2, "CascadeClassifier"):
            raise EngineUnavailable(
                f"OpenCV {cv2.__version__} has no CascadeClassifier; install opencv-python-headless<5."
            )
        cascade_path = os.path.join(cv2.data.haarcascades, "haarcascade_frontalface_default.xml")
        self._cascade = cv2.CascadeClassifier(cascade_path)
        if self._cascade.empty():
            raise EngineUnavailable(f"OpenCV Haar cascade could not be loaded from {cascade_path}")
        self._min_size = min_size
        self._scale = scale_factor
        self._neighbors = min_neighbors

    def detect(self, image_bgr: np.ndarray) -> list[BoundingBox]:
        gray = cv2.equalizeHist(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY))
        rects = self._cascade.detectMultiScale(
            gray,
            scaleFactor=self._scale,
            minNeighbors=self._neighbors,
            minSize=(self._min_size, self._min_size),
        )
        return [BoundingBox(int(x), int(y), int(w), int(h)) for (x, y, w, h) in rects]


class MTCNNFaceDetector:
    """MTCNN, the detector named in the project document."""

    name = "mtcnn"

    def __init__(self, min_confidence: float = 0.90, min_size: int = 20):
        try:
            from mtcnn import MTCNN  # type: ignore
        except ImportError as exc:
            raise EngineUnavailable("The 'mtcnn' package is not installed (pip install -r requirements-ml.txt).") from exc
        self._detector = MTCNN()
        self._min_confidence = min_confidence
        self._min_size = min_size

    def detect(self, image_bgr: np.ndarray) -> list[BoundingBox]:
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        boxes: list[BoundingBox] = []
        for det in self._detector.detect_faces(rgb):
            if det.get("confidence", 0.0) < self._min_confidence:
                continue
            x, y, w, h = det["box"]
            if w >= self._min_size and h >= self._min_size:
                boxes.append(BoundingBox(int(x), int(y), int(w), int(h)))
        return boxes


def build_face_detector(preference: str, min_size: int = 20) -> tuple[FaceDetector, str]:
    """Return (detector, note). MTCNN is preferred; a note explains any fallback."""
    if preference == "mtcnn":
        try:
            return MTCNNFaceDetector(min_size=min_size), ""
        except EngineUnavailable as exc:
            logger.warning("MTCNN unavailable, using OpenCV Haar cascade: %s", exc)
            return HaarFaceDetector(min_size=max(min_size, 30)), f"MTCNN unavailable ({exc}); using OpenCV Haar cascade."
    return HaarFaceDetector(min_size=max(min_size, 30)), ""
