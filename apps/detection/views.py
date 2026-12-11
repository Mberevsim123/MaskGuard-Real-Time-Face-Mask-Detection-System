import csv
import os

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from apps.core.contracts import EngineUnavailable
from apps.core.imaging import decode_image, resize_to_width
from apps.core.permissions import admin_required
from apps.engines import services as engines

from . import services
from .forms import HistoryFilterForm
from .models import DetectionRecord, DetectionSession

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
MAX_FRAME_BYTES = 3 * 1024 * 1024
MAX_FILES_PER_UPLOAD = 10


def live_monitor(request):
    return render(request, "detection/live.html", {
        "status": engines.status(),
        "target_fps": settings.MASKGUARD["TARGET_FPS"],
        "frame_max_width": settings.MASKGUARD["FRAME_MAX_WIDTH"],
    })


# ------------------------------------------------------------------ live JSON API
@require_POST
def api_session_start(request):
    session = services.start_session(request.user, DetectionSession.Source.LIVE, request.POST.get("location", ""))
    return JsonResponse({"session_id": session.pk, "location": session.location})


@require_POST
def api_frame(request):
    try:
        session_id = int(request.POST.get("session_id", ""))
    except ValueError:
        return JsonResponse({"error": "session_id is required."}, status=400)
    session = get_object_or_404(DetectionSession, pk=session_id, user=request.user, source="live", ended_at__isnull=True)
    upload = request.FILES.get("frame")
    if upload is None or upload.size > MAX_FRAME_BYTES:
        return JsonResponse({"error": "Send one JPEG frame under 3 MB in the 'frame' field."}, status=400)
    try:
        image = resize_to_width(decode_image(upload.read()), settings.MASKGUARD["FRAME_MAX_WIDTH"])
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    try:
        return JsonResponse(services.analyze_frame(session, image))
    except EngineUnavailable as exc:
        return JsonResponse({"error": str(exc)}, status=503)


@require_POST
def api_session_end(request, pk):
    session = get_object_or_404(DetectionSession, pk=pk, user=request.user)
    try:
        fps = float(request.POST.get("avg_fps", 0) or 0)
    except ValueError:
        fps = 0.0
    services.end_session(session, fps)
    return JsonResponse({"ok": True})


# ------------------------------------------------------------------ image analysis
@require_http_methods(["GET", "POST"])
def analyze_images(request):
    context = {"status": engines.status(), "max_mb": settings.MASKGUARD["MAX_UPLOAD_MB"], "max_files": MAX_FILES_PER_UPLOAD}
    if request.method == "POST":
        files = request.FILES.getlist("images")
        if not files:
            messages.error(request, "Choose at least one image.")
            return render(request, "detection/analyze.html", context)
        if len(files) > MAX_FILES_PER_UPLOAD:
            messages.error(request, f"Upload at most {MAX_FILES_PER_UPLOAD} images at a time.")
            return render(request, "detection/analyze.html", context)

        session = services.start_session(request.user, DetectionSession.Source.IMAGE, request.POST.get("location", ""))
        results, errors = [], []
        limit = settings.MASKGUARD["MAX_UPLOAD_MB"] * 1024 * 1024
        for f in files:
            if os.path.splitext(f.name)[1].lower() not in ALLOWED_EXTENSIONS:
                errors.append(f"{f.name}: unsupported type (use JPG, PNG, BMP or WebP).")
                continue
            if f.size > limit:
                errors.append(f"{f.name}: larger than {settings.MASKGUARD['MAX_UPLOAD_MB']:g} MB.")
                continue
            try:
                image = decode_image(f.read())
                results.append(services.analyze_upload(session, f.name, image))
            except ValueError:
                errors.append(f"{f.name}: not a readable image.")
            except EngineUnavailable as exc:
                errors.append(str(exc))
                break
        services.end_session(session)
        context.update({"results": results, "errors": errors})
    return render(request, "detection/analyze.html", context)


# ------------------------------------------------------------------ history
def _filtered_records(request):
    form = HistoryFilterForm(request.GET or None)
    qs = DetectionRecord.objects.select_related("session", "session__user")
    if form.is_valid():
        d = form.cleaned_data
        if d["status"] == "violations":
            qs = qs.filter(unmasked_count__gt=0)
        elif d["status"] == "compliant":
            qs = qs.filter(unmasked_count=0, face_count__gt=0)
        if d["engine"]:
            qs = qs.filter(engine=d["engine"])
        if d["source"]:
            qs = qs.filter(session__source=d["source"])
        if d["date_from"]:
            qs = qs.filter(created_at__date__gte=d["date_from"])
        if d["date_to"]:
            qs = qs.filter(created_at__date__lte=d["date_to"])
        if d["q"]:
            from django.db.models import Q

            qs = qs.filter(Q(session__location__icontains=d["q"]) | Q(source_name__icontains=d["q"]))
    return form, qs


def history(request):
    form, qs = _filtered_records(request)
    page = Paginator(qs, 20).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "detection/history.html", {"form": form, "page": page, "querystring": params.urlencode()})


def record_detail(request, pk):
    record = get_object_or_404(DetectionRecord.objects.select_related("session", "session__user"), pk=pk)
    return render(request, "detection/record_detail.html", {"record": record, "faces": record.faces.all()})


@admin_required
@require_POST
def record_delete(request, pk):
    record = get_object_or_404(DetectionRecord, pk=pk)
    if record.image:
        record.image.delete(save=False)
    record.delete()
    messages.success(request, "Record deleted.")
    return redirect("detection:history")


def export_csv(request):
    _, qs = _filtered_records(request)
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="maskguard-records-{timezone.localdate()}.csv"'
    writer = csv.writer(response)
    writer.writerow(["record_id", "time", "location", "source", "engine", "faces", "masked", "unmasked", "latency_ms", "file"])
    for r in qs.iterator():
        writer.writerow([
            r.pk, timezone.localtime(r.created_at).strftime("%Y-%m-%d %H:%M:%S"), r.session.location,
            r.session.source, r.engine, r.face_count, r.masked_count, r.unmasked_count, round(r.latency_ms, 1), r.source_name,
        ])
    return response
