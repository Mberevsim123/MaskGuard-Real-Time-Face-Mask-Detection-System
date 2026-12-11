"""Local CPU engine: detect (MTCNN) -> preprocess (224x224) -> classify (MobileNetV2)."""
from __future__ import annotations

import numpy as np

from apps.core.contracts import FaceResult

from .classifiers import CLASS_ORDER, MaskClassifier, preprocess_faces
from .face_detectors import FaceDetector


class LocalMobileNetV2Engine:
    kind = "local"

    def __init__(
        self,
        detector: FaceDetector,
        classifier: MaskClassifier,
        input_size: int = 224,
        min_face_px: int = 20,
        margin: float = 0.1,
    ):
        self.detector = detector
        self.classifier = classifier
        self.input_size = input_size
        self.min_face_px = min_face_px
        self.margin = margin

    def analyze(self, image_bgr: np.ndarray) -> list[FaceResult]:
        h, w = image_bgr.shape[:2]
        boxes = [b.clipped(w, h) for b in self.detector.detect(image_bgr)]
        boxes = [b for b in boxes if b.w >= self.min_face_px and b.h >= self.min_face_px]
        if not boxes:
            return []
        batch = preprocess_faces(image_bgr, boxes, self.input_size, self.margin)
        scores = self.classifier.predict(batch)
        faces = []
        for box, row in zip(boxes, scores):
            idx = int(np.argmax(row))
            faces.append(FaceResult(box=box, label=CLASS_ORDER[idx], confidence=float(row[idx])))
        return faces
