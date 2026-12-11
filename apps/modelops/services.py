"""Public API of the modelops module."""
from __future__ import annotations

from django.conf import settings
from django.utils import timezone

from .evaluation import EvaluationResult
from .models import ModelEvaluation, TrainingRun

ENGINE_NAMES = {"local": "Local MobileNetV2", "external": "External API"}


def save_evaluation(engine: str, mode: str, result: EvaluationResult, *, training_run=None, model_size_mb=None, note="") -> ModelEvaluation:
    m = result.metrics
    return ModelEvaluation.objects.create(
        engine=engine, mode=mode, training_run=training_run, samples=result.samples, unprocessed=result.unprocessed,
        accuracy=m["accuracy"], precision=m["precision"], recall=m["recall"], f1=m["f1"],
        confusion=m["confusion"], per_class=m["per_class"], mean_latency_ms=result.mean_latency_ms,
        fps=result.fps, model_size_mb=model_size_mb, note=note[:200],
    )


def finish_run(run: TrainingRun, *, ok: bool, error: str = "") -> None:
    run.status = TrainingRun.Status.COMPLETED if ok else TrainingRun.Status.FAILED
    run.finished_at = timezone.now()
    run.error = error[:4000]
    run.save()


def latest_evaluation(engine: str | None = None):
    qs = ModelEvaluation.objects.all()
    if engine:
        qs = qs.filter(engine=engine)
    return qs.first()


def requirements_report(active_engine: str, live_fps: float | None = None, model_size_mb: float | None = None) -> list[dict]:
    """The non-functional requirements of document section 3.4.3, with measured status."""
    cfg = settings.MASKGUARD
    evaluation = latest_evaluation(active_engine) or latest_evaluation()
    size = model_size_mb if model_size_mb is not None else (evaluation.model_size_mb if evaluation else None)

    def status(value, ok):
        return "unknown" if value is None else ("met" if ok(value) else "not_met")

    fps_value = live_fps if live_fps else (evaluation.fps if evaluation and evaluation.fps else None)
    fps_source = "measured in live monitoring" if live_fps else ("measured during evaluation" if fps_value else "")
    return [
        {
            "name": "Detection accuracy", "target": f"at least {cfg['REQUIRED_ACCURACY']:.0%}",
            "value": f"{evaluation.accuracy:.1%}" if evaluation else "Not evaluated yet",
            "status": status(evaluation.accuracy if evaluation else None, lambda v: v >= cfg["REQUIRED_ACCURACY"]),
            "detail": f"{ENGINE_NAMES.get(evaluation.engine, evaluation.engine)} on {evaluation.samples} images" if evaluation else "Run train_model or evaluate_engine.",
        },
        {
            "name": "Processing speed", "target": f"at least {cfg['REQUIRED_FPS']:.0f} frames/s",
            "value": f"{fps_value:.1f} frames/s" if fps_value else "Not measured yet",
            "status": status(fps_value, lambda v: v >= cfg["REQUIRED_FPS"]),
            "detail": fps_source or "Start a live monitoring session.",
        },
        {
            "name": "Model size", "target": f"under {cfg['MAX_MODEL_SIZE_MB']:.0f} MB",
            "value": f"{size:.1f} MB" if size else "No local model file",
            "status": status(size, lambda v: v < cfg["MAX_MODEL_SIZE_MB"]),
            "detail": "Local MobileNetV2 file on disk.",
        },
        {
            "name": "Standard hardware", "target": "no specialised GPU",
            "value": "CPU inference", "status": "met",
            "detail": "The local engine runs on CPU; the external engine needs no local compute.",
        },
    ]
