from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import services
from .models import Alert


def alert_list(request):
    status = request.GET.get("status", "")
    qs = Alert.objects.select_related("handled_by")
    if status in dict(Alert.Status.choices):
        qs = qs.filter(status=status)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    return render(request, "alerts/list.html", {
        "page": page, "status": status, "qs": f"status={status}" if status else "", "statuses": Alert.Status.choices, "counts": services.summary(30),
    })


def alert_detail(request, pk):
    return render(request, "alerts/detail.html", {"alert": get_object_or_404(Alert.objects.select_related("handled_by"), pk=pk)})


@require_POST
def alert_transition(request, pk):
    alert = get_object_or_404(Alert, pk=pk)
    action = request.POST.get("action")
    if action not in {"acknowledge", "resolve", "reopen"}:
        messages.error(request, "Unknown action.")
    else:
        services.transition(alert, action, request.user, request.POST.get("note", "").strip())
        messages.success(request, f"Alert #{alert.pk} marked as {alert.get_status_display().lower()}.")
    return redirect("alerts:detail", pk=alert.pk)


def api_summary(request):
    latest = Alert.objects.order_by("-created_at").first()
    return JsonResponse({
        "open": services.open_count(),
        "latest_id": latest.pk if latest else None,
    })
