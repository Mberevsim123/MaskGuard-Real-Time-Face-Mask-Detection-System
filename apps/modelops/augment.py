"""Training-time augmentation and batching (document 3.2.2), implemented with OpenCV/NumPy.

Defaults follow the document: rotation within -90..+90 degrees and scaling in the range 1-2,
plus shearing, contrast, horizontal flipping and blurring. Everything is configurable from
the `train_model` command because the document also asks for hyper-parameter tuning.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Iterator

import cv2
import numpy as np

from apps.core.contracts import LabeledSample
from apps.engines.classifiers import CLASS_ORDER, preprocess_bgr

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AugmentConfig:
    rotation_deg: float = 90.0
    zoom_min: float = 1.0      # >1 zooms out (same convention as Keras ImageDataGenerator)
    zoom_max: float = 2.0
    shear_deg: float = 15.0
    contrast: tuple[float, float] = (0.7, 1.3)
    brightness: tuple[float, float] = (-25.0, 25.0)
    flip_prob: float = 0.5
    blur_prob: float = 0.2


def augment_image(img: np.ndarray, rng: np.random.Generator, cfg: AugmentConfig) -> np.ndarray:
    h, w = img.shape[:2]
    cx, cy = w / 2.0, h / 2.0
    angle = rng.uniform(-cfg.rotation_deg, cfg.rotation_deg)
    zoom = rng.uniform(cfg.zoom_min, cfg.zoom_max)
    k = math.tan(math.radians(rng.uniform(-cfg.shear_deg, cfg.shear_deg)))

    rot = np.vstack([cv2.getRotationMatrix2D((cx, cy), angle, 1.0 / zoom), [0, 0, 1]])
    shear = np.array([[1, k, -k * cy], [0, 1, 0], [0, 0, 1]], dtype=np.float64)
    out = cv2.warpAffine(img, (rot @ shear)[:2], (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

    if rng.random() < cfg.flip_prob:
        out = cv2.flip(out, 1)
    alpha = rng.uniform(*cfg.contrast)
    beta = rng.uniform(*cfg.brightness)
    out = cv2.convertScaleAbs(out, alpha=alpha, beta=beta)
    if rng.random() < cfg.blur_prob:
        ksize = int(rng.choice([3, 5]))
        out = cv2.GaussianBlur(out, (ksize, ksize), 0)
    return out


def load_resized(path: str, size: int) -> np.ndarray | None:
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        logger.warning("Skipping unreadable image: %s", path)
        return None
    return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)


def one_hot(sample: LabeledSample) -> np.ndarray:
    vec = np.zeros(len(CLASS_ORDER), dtype=np.float32)
    vec[CLASS_ORDER.index(sample.label)] = 1.0
    return vec


def batches(
    samples: list[LabeledSample], batch_size: int, size: int = 224, augment: AugmentConfig | None = None,
    shuffle: bool = False, seed: int = 0, epoch: int = 0,
) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Yield (x, y): x in [-1, 1] (MobileNetV2 scaling), y one-hot in CLASS_ORDER."""
    rng = np.random.default_rng(seed + epoch)
    order = np.arange(len(samples))
    if shuffle:
        rng.shuffle(order)
    xs, ys = [], []
    for idx in order:
        sample = samples[int(idx)]
        img = load_resized(sample.path, size)
        if img is None:
            continue
        if augment is not None:
            img = augment_image(img, rng, augment)
        xs.append(preprocess_bgr(img, size))
        ys.append(one_hot(sample))
        if len(xs) == batch_size:
            yield np.stack(xs), np.stack(ys)
            xs, ys = [], []
    if xs:
        yield np.stack(xs), np.stack(ys)
