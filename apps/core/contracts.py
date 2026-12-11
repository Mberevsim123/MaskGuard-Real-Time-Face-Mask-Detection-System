"""Shared contracts used by every module.

This file is the *only* thing the inference engines, detection and alerts have in
common. It is framework-free (no Django imports) so adapters stay unit-testable.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol

import numpy as np


class MaskLabel(str, Enum):
    WITH_MASK = "with_mask"
    WITHOUT_MASK = "without_mask"

    @property
    def display(self) -> str:
        return "Mask" if self is MaskLabel.WITH_MASK else "No mask"

    @property
    def hex_color(self) -> str:
        # Section 3.4.3: green box for masked faces, red box for unmasked faces.
        return "#1E8E5A" if self is MaskLabel.WITH_MASK else "#D6322F"

    @property
    def bgr_color(self) -> tuple[int, int, int]:
        return (90, 142, 30) if self is MaskLabel.WITH_MASK else (47, 50, 214)


@dataclass(frozen=True)
class BoundingBox:
    x: int
    y: int
    w: int
    h: int

    def clipped(self, width: int, height: int) -> "BoundingBox":
        x1, y1 = max(0, self.x), max(0, self.y)
        x2, y2 = min(width, self.x + self.w), min(height, self.y + self.h)
        return BoundingBox(x1, y1, max(0, x2 - x1), max(0, y2 - y1))

    def expanded(self, margin: float, width: int, height: int) -> "BoundingBox":
        dx, dy = int(self.w * margin), int(self.h * margin)
        return BoundingBox(self.x - dx, self.y - dy, self.w + 2 * dx, self.h + 2 * dy).clipped(width, height)

    def to_dict(self) -> dict:
        return {"x": self.x, "y": self.y, "w": self.w, "h": self.h}


@dataclass(frozen=True)
class FaceResult:
    box: BoundingBox
    label: MaskLabel
    confidence: float

    def to_dict(self) -> dict:
        return {
            "box": self.box.to_dict(),
            "label": self.label.value,
            "label_display": self.label.display,
            "confidence": round(float(self.confidence), 4),
            "color": self.label.hex_color,
        }


@dataclass
class DetectionOutput:
    faces: list[FaceResult]
    engine: str
    latency_ms: float
    frame_width: int
    frame_height: int
    fallback_used: bool = False
    notice: str = ""

    @property
    def masked_count(self) -> int:
        return sum(1 for f in self.faces if f.label is MaskLabel.WITH_MASK)

    @property
    def unmasked_count(self) -> int:
        return sum(1 for f in self.faces if f.label is MaskLabel.WITHOUT_MASK)

    def to_dict(self) -> dict:
        return {
            "engine": self.engine,
            "latency_ms": round(self.latency_ms, 1),
            "frame": {"width": self.frame_width, "height": self.frame_height},
            "faces": [f.to_dict() for f in self.faces],
            "masked": self.masked_count,
            "unmasked": self.unmasked_count,
            "fallback_used": self.fallback_used,
            "notice": self.notice,
        }


class EngineError(Exception):
    """Base error for anything that goes wrong inside an inference engine."""


class EngineUnavailable(EngineError):
    """The engine cannot run right now (missing model, network down, bad credentials)."""


class EngineResponseError(EngineError):
    """The engine ran but returned something we cannot interpret."""


class InferenceEngine(Protocol):
    """Port implemented by the local CPU model and by the external API adapter.

    Both must satisfy the same contract so they are interchangeable:
    BGR image in, list of FaceResult (box + mask/no-mask label + confidence) out.
    """

    kind: str

    def analyze(self, image_bgr: np.ndarray) -> list[FaceResult]: ...


@dataclass
class LabeledSample:
    path: str
    label: MaskLabel
    extra: dict = field(default_factory=dict)
