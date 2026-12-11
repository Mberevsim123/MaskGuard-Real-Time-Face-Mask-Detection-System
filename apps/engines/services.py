"""Public API of the engines module.

Everything the rest of the system may call lives here:
    analyze(image)            -> DetectionOutput  (active engine, with automatic failover)
    status()                  -> readiness of both engines (for dashboards)
    test_engine(kind)         -> one-off self test used by the settings page
    set_active_engine(kind)   -> switch engines
    build_engine(kind)        -> fresh, uncached engine (used by evaluation tooling)
"""
from __future__ import annotations

import importlib.util
import logging
import os
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

import cv2
import numpy as np

from apps.core.contracts import DetectionOutput, EngineError, EngineUnavailable, InferenceEngine

from .classifiers import KerasMaskClassifier
from .external_engine import ExternalAPIEngine, ExternalSettings
from .face_detectors import build_face_detector
from .local_engine import LocalMobileNetV2Engine
from .models import EngineSelection, ExternalEngineConfig, LocalEngineConfig

logger = logging.getLogger(__name__)

SNAPSHOT_TTL = 3.0       # seconds the DB config is cached in-process
FAILURE_COOLDOWN = 30.0  # seconds a failing engine is skipped when a fallback exists
LABELS = dict(EngineSelection.Kind.choices)

_lock = threading.Lock()
_snapshot: tuple | None = None
_engines: dict[str, tuple[str, InferenceEngine, str]] = {}
_cooldown_until: dict[str, float] = {}


def engine_label(kind: str) -> str:
    return LABELS.get(kind, kind)


def invalidate_cache() -> None:
    global _snapshot
    with _lock:
        _snapshot = None
        _cooldown_until.clear()


def _load_config():
    global _snapshot
    now = time.monotonic()
    with _lock:
        if _snapshot and now - _snapshot[0] < SNAPSHOT_TTL:
            return _snapshot[1:]
    loaded = (EngineSelection.load(), LocalEngineConfig.load(), ExternalEngineConfig.load())
    with _lock:
        _snapshot = (now, *loaded)
    return loaded


def _external_endpoint_url(cfg: ExternalEngineConfig) -> str:
    base_url = os.environ.get("ROBOFLOW_API_URL", "").strip()
    if not base_url:
        return cfg.endpoint_url

    model_id = os.environ.get("ROBOFLOW_MODEL_ID", "").strip().strip("/")
    if not model_id:
        return ""

    parts = urlsplit(base_url)
    path = parts.path.rstrip("/")
    encoded_model_id = quote(model_id, safe="/")
    if not path.endswith(f"/{encoded_model_id}") and path != encoded_model_id:
        path = f"{path}/{encoded_model_id}"
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, parts.fragment))


def _external_settings(cfg: ExternalEngineConfig) -> ExternalSettings:
    keys = tuple(k.strip() for k in cfg.bbox_keys.split(",") if k.strip())
    if len(keys) != 4:
        keys = ("x", "y", "width", "height")
    roboflow_configured = bool(os.environ.get("ROBOFLOW_API_URL", "").strip())
    return ExternalSettings(
        endpoint_url=_external_endpoint_url(cfg),
        api_key=os.environ.get(cfg.api_key_env, ""),
        auth_mode="bearer" if roboflow_configured else cfg.auth_mode,
        auth_name=cfg.auth_name,
        request_mode="base64_body" if roboflow_configured else cfg.request_mode,
        file_field=cfg.file_field,
        timeout=cfg.timeout_seconds,
        label_map=dict(cfg.label_map),
        predictions_path=cfg.predictions_path,
        label_key=cfg.label_key,
        confidence_key=cfg.confidence_key,
        bbox_format=cfg.bbox_format,
        bbox_keys=keys,  # type: ignore[arg-type]
        bbox_container=cfg.bbox_container,
        bbox_normalized=cfg.bbox_normalized,
        extra_params={k: str(v) for k, v in (cfg.extra_params or {}).items()},
        verify_ssl=cfg.verify_ssl,
    )


def _build_local(cfg: LocalEngineConfig) -> tuple[InferenceEngine, str]:
    detector, note = build_face_detector(cfg.face_detector, cfg.min_face_px)
    classifier = KerasMaskClassifier(cfg.model_path)
    return LocalMobileNetV2Engine(detector, classifier, cfg.input_size, cfg.min_face_px), note


def _build_external(cfg: ExternalEngineConfig) -> tuple[InferenceEngine, str]:
    return ExternalAPIEngine(_external_settings(cfg)), ""


def build_engine(kind: str) -> tuple[InferenceEngine, str]:
    """Fresh (uncached) engine from the stored configuration."""
    _, local_cfg, ext_cfg = (EngineSelection.load(), LocalEngineConfig.load(), ExternalEngineConfig.load())
    return _build_local(local_cfg) if kind == "local" else _build_external(ext_cfg)


def _get_engine(kind: str, local_cfg, ext_cfg) -> tuple[InferenceEngine, str]:
    cfg = local_cfg if kind == "local" else ext_cfg
    endpoint = _external_settings(cfg).endpoint_url if kind == "external" else ""
    key_present = bool(os.environ.get(getattr(cfg, "api_key_env", ""), ""))
    fingerprint = f"{cfg.updated_at.isoformat()}|{endpoint}|{key_present}"
    cached = _engines.get(kind)
    if cached and cached[0] == fingerprint:
        return cached[1], cached[2]
    engine, note = _build_local(cfg) if kind == "local" else _build_external(cfg)
    _engines[kind] = (fingerprint, engine, note)
    return engine, note


def analyze(image_bgr: np.ndarray) -> DetectionOutput:
    """Run the active engine; fall back to the other one when allowed."""
    selection, local_cfg, ext_cfg = _load_config()
    other = "external" if selection.active_engine == "local" else "local"
    order = [selection.active_engine] + ([other] if selection.fallback_enabled else [])
    h, w = image_bgr.shape[:2]
    problems: list[str] = []

    for idx, kind in enumerate(order):
        is_last = idx == len(order) - 1
        if not is_last and _cooldown_until.get(kind, 0) > time.monotonic():
            problems.append(f"{engine_label(kind)} skipped after a recent failure")
            continue
        started = time.perf_counter()
        try:
            engine, note = _get_engine(kind, local_cfg, ext_cfg)
            faces = engine.analyze(image_bgr)
        except EngineError as exc:
            logger.warning("Engine %s failed: %s", kind, exc)
            _cooldown_until[kind] = time.monotonic() + FAILURE_COOLDOWN
            problems.append(f"{engine_label(kind)}: {exc}")
            continue
        latency = (time.perf_counter() - started) * 1000.0
        faces = [f for f in faces if f.confidence >= selection.confidence_threshold]
        notice = "; ".join(problems + ([note] if note else []))
        return DetectionOutput(
            faces=faces, engine=kind, latency_ms=latency, frame_width=w, frame_height=h,
            fallback_used=idx > 0, notice=notice,
        )
    raise EngineUnavailable("No detection engine is available. " + "; ".join(problems))


# ---------------------------------------------------------------- status & self-tests
def _local_readiness(cfg: LocalEngineConfig) -> dict:
    path = Path(cfg.model_path)
    problems = []
    has_tf = importlib.util.find_spec("tensorflow") is not None
    has_mtcnn = importlib.util.find_spec("mtcnn") is not None
    has_haar = hasattr(cv2, "CascadeClassifier")
    if not path.exists():
        problems.append("Model file not found. Train one with `python manage.py train_model`.")
    if not has_tf:
        problems.append("TensorFlow is not installed.")
    if cfg.face_detector == "mtcnn" and not has_mtcnn and not has_haar:
        problems.append("No face detector available (install mtcnn).")
    detector = "mtcnn" if (cfg.face_detector == "mtcnn" and has_mtcnn) else ("opencv-haar" if has_haar else None)
    return {
        "ready": not problems,
        "problems": problems,
        "model_path": str(path),
        "model_size_mb": round(path.stat().st_size / 1_000_000, 2) if path.exists() else None,
        "detector": detector,
    }


def _external_readiness(cfg: ExternalEngineConfig) -> dict:
    problems = []
    endpoint_url = _external_endpoint_url(cfg)
    if os.environ.get("ROBOFLOW_API_URL", "").strip() and not os.environ.get("ROBOFLOW_MODEL_ID", "").strip():
        problems.append("ROBOFLOW_MODEL_ID is not set.")
    elif not endpoint_url:
        problems.append("Endpoint URL is not set.")
    key_present = bool(os.environ.get(cfg.api_key_env, ""))
    if cfg.auth_mode != "none" and not key_present:
        problems.append(f"Environment variable {cfg.api_key_env} is empty.")
    return {"ready": not problems, "problems": problems, "key_present": key_present, "endpoint": endpoint_url}


def status() -> dict:
    selection, local_cfg, ext_cfg = _load_config()
    return {
        "active": selection.active_engine,
        "active_label": engine_label(selection.active_engine),
        "fallback_enabled": selection.fallback_enabled,
        "confidence_threshold": selection.confidence_threshold,
        "local": _local_readiness(local_cfg),
        "external": _external_readiness(ext_cfg),
    }


def test_engine(kind: str) -> dict:
    """Self-test with a synthetic frame. Proves the engine loads, authenticates and parses."""
    rng = np.random.default_rng(7)
    frame = rng.integers(60, 200, size=(480, 640, 3), dtype=np.uint8)
    started = time.perf_counter()
    try:
        engine, note = build_engine(kind)
        if kind == "local":
            size = engine.input_size  # force the Keras model to load and run once
            engine.classifier.predict(np.zeros((1, size, size, 3), dtype=np.float32))
        faces = engine.analyze(frame)
    except EngineError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception as exc:  # corrupt model file etc. - surface it instead of a 500
        logger.exception("Engine self-test crashed")
        return {"ok": False, "message": f"{exc.__class__.__name__}: {exc}"}
    return {
        "ok": True,
        "message": "Engine responded and its output was understood." + (f" {note}" if note else ""),
        "latency_ms": round((time.perf_counter() - started) * 1000.0, 1),
        "faces_on_test_frame": len(faces),
    }


def set_active_engine(kind: str) -> None:
    selection = EngineSelection.load()
    selection.active_engine = kind
    selection.save()


def local_model_path() -> str:
    return LocalEngineConfig.load().model_path
