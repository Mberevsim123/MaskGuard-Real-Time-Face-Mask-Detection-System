from django.conf import settings
from django.db import models
from django.utils import timezone


class Alert(models.Model):
    """Raised when a person without a mask is detected.

    ``session_id`` is a plain integer on purpose: alerts must not depend on the
    detection module's tables, only on the event it publishes.
    """

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ACKNOWLEDGED = "acknowledged", "Acknowledged"
        RESOLVED = "resolved", "Resolved"

    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    session_id = models.PositiveIntegerField(db_index=True)
    location = models.CharField(max_length=120, default="Unspecified")
    engine = models.CharField(max_length=16)
    face_count = models.PositiveSmallIntegerField(default=1)
    unmasked_count = models.PositiveSmallIntegerField(default=1)
    max_confidence = models.FloatField(default=0.0)
    snapshot = models.FileField(upload_to="records/", blank=True, max_length=255)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.OPEN, db_index=True)
    handled_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="handled_alerts")
    handled_at = models.DateTimeField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "-created_at"])]

    def __str__(self):
        return f"Alert #{self.pk} ({self.status}) @ {self.location}"
