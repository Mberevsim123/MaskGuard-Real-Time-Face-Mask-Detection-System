"""External API adapter.

Turns *any* hosted face-mask detector into the same contract as the local model
(document section 3.4.3): detect every face in the frame, label it with/without mask,
give a confidence score and a bounding box. Provider differences live in configuration
(`ExternalSettings`), not in code, so the rest of the system never knows which engine ran.
"""
from __future__ import annotations

import base64
import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import requests

from apps.core.contracts import (
    BoundingBox,
    EngineResponseError,
    EngineUnavailable,
    FaceResult,
    MaskLabel,
)
from apps.core.imaging import encode_jpeg

logger = logging.getLogger(__name__)


def normalise_label(raw: Any) -> str:
    return str(raw).strip().lower().replace("-", "_").replace(" ", "_")


DEFAULT_LABEL_MAP = {
    "mask": "with_mask",
    "with_mask": "with_mask",
    "withmask": "with_mask",
    "mask_on": "with_mask",
    "masked": "with_mask",
    "no_mask": "without_mask",
    "nomask": "without_mask",
    "without_mask": "without_mask",
    "withoutmask": "without_mask",
    "mask_off": "without_mask",
    "unmasked": "without_mask",
    # Improper use is non-compliant; the document's classifier is binary, so fold it in.
    "mask_weared_incorrect": "without_mask",
    "incorrect_mask": "without_mask",
}


@dataclass
class ExternalSettings:
    endpoint_url: str
    api_key: str = ""
    auth_mode: str = "query"  # query | header | bearer | none
    auth_name: str = "api_key"
    request_mode: str = "base64_body"  # base64_body | multipart | json_base64
    file_field: str = "file"
    timeout: float = 10.0
    min_confidence: float = 0.0
    label_map: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_LABEL_MAP))
    predictions_path: str = "predictions"
    label_key: str = "class"
    confidence_key: str = "confidence"
    bbox_format: str = "xywh_center"  # xywh_center | xywh_topleft | xyxy
    bbox_keys: tuple[str, str, str, str] = ("x", "y", "width", "height")
    bbox_container: str = ""  # key holding the box when it is nested (dict or [a,b,c,d])
    bbox_normalized: bool = False  # box values are fractions of the frame size
    extra_params: dict[str, str] = field(default_factory=dict)
    verify_ssl: bool = True


def _dig(payload: Any, path: str) -> Any:
    """Resolve 'a.b.0.c' in nested dict/list data; empty path returns payload itself."""
    current = payload
    if not path:
        return current
    for part in path.split("."):
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(part)
    return current


def _to_box(item: dict, s: ExternalSettings, fw: int, fh: int) -> BoundingBox:
    src = item[s.bbox_container] if s.bbox_container else item
    if isinstance(src, (list, tuple)):
        a, b, c, d = (float(v) for v in src[:4])
    else:
        a, b, c, d = (float(src[k]) for k in s.bbox_keys)
    if s.bbox_normalized:
        a, c = a * fw, c * fw
        b, d = b * fh, d * fh
    if s.bbox_format == "xywh_center":
        x, y, w, h = a - c / 2, b - d / 2, c, d
    elif s.bbox_format == "xywh_topleft":
        x, y, w, h = a, b, c, d
    elif s.bbox_format == "xyxy":
        x, y, w, h = a, b, c - a, d - b
    else:
        raise EngineResponseError(f"Unknown bbox_format '{s.bbox_format}'.")
    return BoundingBox(int(round(x)), int(round(y)), int(round(w)), int(round(h))).clipped(fw, fh)


def parse_predictions(payload: Any, s: ExternalSettings, frame_w: int, frame_h: int) -> list[FaceResult]:
    """Map a provider JSON response onto the internal FaceResult contract."""
    try:
        items = _dig(payload, s.predictions_path)
    except (KeyError, IndexError, ValueError) as exc:
        raise EngineResponseError(
            f"Response has no '{s.predictions_path}' field; check the predictions path setting."
        ) from exc
    if not isinstance(items, list):
        raise EngineResponseError(f"'{s.predictions_path}' is not a list in the API response.")

    label_map = {normalise_label(k): v for k, v in s.label_map.items()}
    faces: list[FaceResult] = []
    for item in items:
        try:
            raw_label = normalise_label(item[s.label_key])
            confidence = float(item[s.confidence_key])
            box = _to_box(item, s, frame_w, frame_h)
        except (KeyError, TypeError, ValueError, IndexError) as exc:
            raise EngineResponseError(f"Prediction is missing an expected field: {exc!r}") from exc
        mapped = label_map.get(raw_label)
        if mapped is None:
            logger.debug("Ignoring external label %r (not in label map)", raw_label)
            continue  # e.g. a generic "face" or "person" class
        if confidence > 1.0:  # some APIs report percentages
            confidence /= 100.0
        if box.w <= 0 or box.h <= 0 or confidence < s.min_confidence:
            continue
        faces.append(FaceResult(box=box, label=MaskLabel(mapped), confidence=min(confidence, 1.0)))
    return faces


class ExternalAPIEngine:
    kind = "external"

    def __init__(self, settings: ExternalSettings, session: requests.Session | None = None):
        if not settings.endpoint_url:
            raise EngineUnavailable("External API endpoint URL is not configured.")
        if settings.auth_mode != "none" and not settings.api_key:
            raise EngineUnavailable("External API key is missing. Set the environment variable named in the engine settings.")
        self.s = settings
        self._http = session or requests.Session()

    def _build_request(self, jpeg: bytes) -> dict:
        s = self.s
        params = dict(s.extra_params)
        headers: dict[str, str] = {}
        if s.auth_mode == "query":
            params[s.auth_name] = s.api_key
        elif s.auth_mode == "header":
            headers[s.auth_name] = s.api_key
        elif s.auth_mode == "bearer":
            headers["Authorization"] = f"Bearer {s.api_key}"
        kwargs: dict[str, Any] = {"params": params, "headers": headers}
        if s.request_mode == "multipart":
            kwargs["files"] = {s.file_field: ("frame.jpg", jpeg, "image/jpeg")}
        elif s.request_mode == "json_base64":
            kwargs["json"] = {s.file_field: base64.b64encode(jpeg).decode("ascii")}
        else:  # base64_body (Roboflow style)
            kwargs["data"] = base64.b64encode(jpeg).decode("ascii")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        return kwargs

    def analyze(self, image_bgr: np.ndarray) -> list[FaceResult]:
        h, w = image_bgr.shape[:2]
        jpeg = encode_jpeg(image_bgr, 85)
        try:
            resp = self._http.post(
                self.s.endpoint_url, timeout=self.s.timeout, verify=self.s.verify_ssl, **self._build_request(jpeg)
            )
        except requests.Timeout as exc:
            raise EngineUnavailable(f"External API timed out after {self.s.timeout:g}s.") from exc
        except requests.RequestException as exc:
            raise EngineUnavailable(f"External API is unreachable: {exc.__class__.__name__}.") from exc

        if resp.status_code in (401, 403):
            raise EngineUnavailable(f"External API rejected the credentials (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise EngineUnavailable("External API rate limit reached (HTTP 429).")
        if resp.status_code >= 400:
            raise EngineResponseError(f"External API returned HTTP {resp.status_code}: {resp.text[:160]}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise EngineResponseError("External API did not return JSON.") from exc
        return parse_predictions(payload, self.s, w, h)
