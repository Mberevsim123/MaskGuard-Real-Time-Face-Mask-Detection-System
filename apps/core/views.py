from django.conf import settings
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.utils._os import safe_join


def protected_media(request, path):
    """Serve snapshots only to signed-in users (the middleware enforces login)."""
    try:
        full_path = safe_join(settings.MEDIA_ROOT, path)
    except Exception as exc:  # SuspiciousFileOperation -> treat as missing
        raise Http404 from exc
    try:
        response = FileResponse(open(full_path, "rb"))
    except (FileNotFoundError, IsADirectoryError, PermissionError) as exc:
        raise Http404 from exc
    response["Cache-Control"] = "private, max-age=3600"
    return response


def permission_denied(request, exception=None):
    return render(request, "403.html", status=403)
