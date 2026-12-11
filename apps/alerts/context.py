from . import services


def alert_badge(request):
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        return {"open_alert_count": services.open_count()}
    return {}
