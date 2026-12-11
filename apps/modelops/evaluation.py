"""Engine-agnostic evaluation: run any predictor over labelled samples and score it."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

import cv2
import numpy as np

from apps.core.contracts import LabeledSample, MaskLabel
from apps.engines.classifiers import CLASS_ORDER, MaskClassifier, preprocess_bgr

from .metrics import compute_metrics, label_index

PredictFn = Callable[[np.ndarray], Optional[MaskLabel]]


@dataclass
class EvaluationResult:
    metrics: dict
    samples: int
    unprocessed: int
    mean_latency_ms: float

    @property
    def fps(self) -> float:
        return 1000.0 / self.mean_latency_ms if self.mean_latency_ms > 0 else 0.0


def classifier_predictor(classifier: MaskClassifier, size: int = 224) -> PredictFn:
    """Score the MobileNetV2 classifier alone on (already cropped) face images."""

    def predict(img: np.ndarray) -> Optional[MaskLabel]:
        batch = preprocess_bgr(img, size)[None, ...]
        return CLASS_ORDER[int(np.argmax(classifier.predict(batch)[0]))]

    return predict


def pipeline_predictor(engine) -> PredictFn:
    """Score a full engine (local pipeline or external API): the largest face decides."""

    def predict(img: np.ndarray) -> Optional[MaskLabel]:
        faces = engine.analyze(img)
        if not faces:
            return None
        return max(faces, key=lambda f: f.box.w * f.box.h).label

    return predict


def evaluate_samples(samples: list[LabeledSample], predict: PredictFn, limit: int | None = None, progress=None) -> EvaluationResult:
    subset = samples[:limit] if limit else samples
    y_true, y_pred, latencies, missed = [], [], [], 0
    for i, sample in enumerate(subset, 1):
        img = cv2.imread(sample.path, cv2.IMREAD_COLOR)
        if img is None:
            missed += 1
            continue
        started = time.perf_counter()
        label = predict(img)
        latencies.append((time.perf_counter() - started) * 1000.0)
        if label is None:  # no face found: reported separately, not scored
            missed += 1
            continue
        y_true.append(label_index(sample.label))
        y_pred.append(label_index(label))
        if progress and i % 50 == 0:
            progress(f"  evaluated {i}/{len(subset)}")
    metrics = compute_metrics(y_true, y_pred)
    return EvaluationResult(metrics=metrics, samples=len(y_true), unprocessed=missed,
                            mean_latency_ms=float(np.mean(latencies)) if latencies else 0.0)
