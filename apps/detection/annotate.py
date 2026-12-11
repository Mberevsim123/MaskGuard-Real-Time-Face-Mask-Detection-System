"""Output module: green box = mask, red box = no mask, confidence on every box."""
from __future__ import annotations

import cv2
import numpy as np

from apps.core.contracts import FaceResult


def draw_annotations(image_bgr: np.ndarray, faces: list[FaceResult]) -> np.ndarray:
    out = image_bgr.copy()
    h, w = out.shape[:2]
    scale = max(0.5, min(w, h) / 900)
    thickness = max(2, int(round(3 * scale)))
    for face in faces:
        b, color = face.box, face.label.bgr_color
        cv2.rectangle(out, (b.x, b.y), (b.x + b.w, b.y + b.h), color, thickness)
        text = f"{face.label.display} {face.confidence * 100:.0f}%"
        (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, max(1, thickness - 1))
        top = max(0, b.y - th - base - 6)
        cv2.rectangle(out, (b.x, top), (b.x + tw + 10, top + th + base + 6), color, -1)
        cv2.putText(out, text, (b.x + 5, top + th + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, (255, 255, 255), max(1, thickness - 1), cv2.LINE_AA)
    return out
