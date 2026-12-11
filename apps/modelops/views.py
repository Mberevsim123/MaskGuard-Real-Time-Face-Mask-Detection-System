from django.shortcuts import render

from apps.engines import services as engines

from . import services
from .models import ModelEvaluation, TrainingRun


def overview(request):
    status = engines.status()
    runs = list(TrainingRun.objects.all()[:10])
    latest_run = next((r for r in runs if r.status == TrainingRun.Status.COMPLETED), None)
    latest = {kind: services.latest_evaluation(kind) for kind in ("local", "external")}
    return render(request, "modelops/overview.html", {
        "status": status,
        "latest": latest,
        "evaluations": ModelEvaluation.objects.all()[:10],
        "runs": runs,
        "latest_run": latest_run,
        "history": latest_run.history if latest_run else {},
        "requirements": services.requirements_report(status["active"], model_size_mb=status["local"]["model_size_mb"]),
    })
