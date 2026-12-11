"""Dashboard composes read-only summaries from other modules' public services."""
from django.http import JsonResponse
from django.shortcuts import render

from apps.alerts import services as alerts
from apps.detection import services as detection
from apps.engines import services as engines
from apps.modelops import services as modelops

DAY_OPTIONS = (7, 14, 30)


def _days(request) -> int:
    try:
        value = int(request.GET.get("days", 14))
    except ValueError:
        return 14
    return value if value in DAY_OPTIONS else 14


def index(request):
    days = _days(request)
    status = engines.status()
    comp = detection.compliance_summary(days)
    perf = detection.performance_summary(days)
    return render(request, "dashboard/index.html", {
        "days": days,
        "day_options": DAY_OPTIONS,
        "status": status,
        "comp": comp,
        "perf": perf,
        "alert_summary": alerts.summary(days),
        "latest_alerts": alerts.latest_alerts(5),
        "recent": detection.recent_records(6),
        "requirements": modelops.requirements_report(
            status["active"], live_fps=perf["avg_fps"], model_size_mb=status["local"]["model_size_mb"]
        ),
    })


def api_summary(request):
    days = _days(request)
    return JsonResponse({
        "days": days,
        "compliance": detection.compliance_summary(days),
        "trend": detection.daily_trend(days),
        "hourly_violations": detection.hourly_violations(days),
    })
