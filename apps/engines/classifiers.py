"""Preprocessing module + mask classification module (MobileNetV2, 224x224)."""
from __future__ import annotations

import logging
import os
import threading
from typing import Protocol, Sequence

import cv2
import numpy as np

from apps.core.contracts import BoundingBox, EngineUnavailable, MaskLabel

logger = logging.getLogger(__name__)

# Index of each output neuron. Training (modelops) and inference MUST agree on this.
CLASS_ORDER: tuple[MaskLabel, MaskLabel] = (MaskLabel.WITH_MASK, MaskLabel.WITHOUT_MASK)


def preprocess_bgr(face_bgr: np.ndarray, size: int = 224) -> np.ndarray:
    """Resize to size x size, BGR->RGB, scale to [-1, 1].

    Identical to ``tf.keras.applications.mobilenet_v2.preprocess_input`` (document 3.2.2)
    but implemented in NumPy so training/inference share one tested function.
    """
    resized = cv2.resize(face_bgr, (size, size), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB).astype(np.float32)
    return rgb / 127.5 - 1.0


def preprocess_faces(image_bgr: np.ndarray, boxes: Sequence[BoundingBox], size: int = 224, margin: float = 0.1) -> np.ndarray:
    h, w = image_bgr.shape[:2]
    crops = []
    for box in boxes:
        b = box.expanded(margin, w, h)
        crop = image_bgr[b.y : b.y + b.h, b.x : b.x + b.w]
        crops.append(preprocess_bgr(crop, size))
    return np.stack(crops, axis=0) if crops else np.empty((0, size, size, 3), dtype=np.float32)


class MaskClassifier(Protocol):
    def predict(self, batch: np.ndarray) -> np.ndarray:
        """(N, size, size, 3) -> (N, 2) scores ordered as CLASS_ORDER."""


class KerasMaskClassifier:
    """Loads the fine-tuned MobileNetV2 model lazily and runs it on CPU."""

    def __init__(self, model_path: str):
        self.model_path = model_path
        self._model = None
        self._loaded_mtime = 0.0
        self._lock = threading.Lock()

    def _current_mtime(self) -> float:
        try:
            return os.path.getmtime(self.model_path)
        except OSError:
            return 0.0

    def _load(self):
        if self._model is not None and self._current_mtime() == self._loaded_mtime:
            return self._model  # fast path; a retrained file triggers a reload below
        with self._lock:
            if self._model is not None and self._current_mtime() == self._loaded_mtime:
                return self._model
            if not os.path.exists(self.model_path):
                raise EngineUnavailable(
                    f"Model file not found at {self.model_path}. Train it with "
                    "`python manage.py train_model --dataset <folder>` or switch to the external engine."
                )
            try:
                import tensorflow as tf  # type: ignore
            except ImportError as exc:
                raise EngineUnavailable("TensorFlow is not installed (pip install -r requirements-ml.txt).") from exc
            logger.info("Loading mask classifier from %s", self.model_path)
            self._loaded_mtime = self._current_mtime()
            self._model = tf.keras.models.load_model(self.model_path, compile=False)
            return self._model

    def predict(self, batch: np.ndarray) -> np.ndarray:
        model = self._load()
        with self._lock:  # Keras models are not guaranteed thread-safe
            out = model(batch, training=False)
        return np.asarray(out)
