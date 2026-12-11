"""Public API of the alerts module."""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.urls import reverse
from django.utils import timezone

from apps.accounts import services as accounts

from .models import Alert

logger = logging.getLogger(__name__)


def raise_alert(*, session_id, location, engine, face_count, unmasked_count, max_confidence, snapshot_name="", detected_at=None, **_ignored):
    """Create an alert unless one for the same session was raised within the cooldown window."""
    cooldown = timedelta(seconds=settings.MASKGUARD["ALERT_COOLDOWN_SECONDS"])
    when = detected_at or timezone.now()
    if Alert.objects.filter(session_id=session_id, created_at__gte=when - cooldown).exists():
        return None
    alert = Alert.objects.create(
        created_at=when, session_id=session_id, location=location, engine=engine, face_count=face_count,
        unmasked_count=unmasked_count, max_confidence=max_confidence,
    )
    if snapshot_name:
        alert.snapshot.name = snapshot_name  # reuse the file already stored by detection
        alert.save(update_fields=["snapshot"])
    _notify(alert)
    return alert


def _notify(alert: Alert) -> None:
    recipients = accounts.alert_recipient_emails()
    if not recipients:
        return
    try:
        send_mail(
            subject=f"[MaskGuard] No-mask alert at {alert.location}",
            message=(
                f"{alert.unmasked_count} person(s) without a mask were detected at {alert.location} "
                f"at {timezone.localtime(alert.created_at):%Y-%m-%d %H:%M:%S} "
                f"(confidence {alert.max_confidence:.0%}, engine: {alert.engine}).\n"
                f"Review: {reverse('alerts:detail', args=[alert.pk])}"
            ),
            from_email=None,
            recipient_list=recipients,
            fail_silently=True,
        )
    except Exception:  # an email outage must never break detection
        logger.exception("Could not send alert email")


def transition(alert: Alert, action: str, user, note: str = "") -> Alert:
    target = {"acknowledge": Alert.Status.ACKNOWLEDGED, "resolve": Alert.Status.RESOLVED, "reopen": Alert.Status.OPEN}[action]
    alert.status = target
    alert.handled_by = None if target == Alert.Status.OPEN else user
    alert.handled_at = None if target == Alert.Status.OPEN else timezone.now()
    if note:
        alert.note = note[:1000]
    alert.save()
    return alert


def open_count() -> int:
    return Alert.objects.filter(status=Alert.Status.OPEN).count()


def summary(days: int = 14) -> dict:
    since = timezone.now() - timedelta(days=days)
    qs = Alert.objects.filter(created_at__gte=since)
    return {
        "open": open_count(),
        "total": qs.count(),
        "acknowledged": qs.filter(status=Alert.Status.ACKNOWLEDGED).count(),
        "resolved": qs.filter(status=Alert.Status.RESOLVED).count(),
    }


def latest_alerts(limit: int = 5):
    return Alert.objects.order_by("-created_at")[:limit]
