from django.conf import settings
from django.db import models
from django.utils import timezone


class DetectionSession(models.Model):
    """One live-monitoring run or one batch of uploaded images."""

    class Source(models.TextChoices):
        LIVE = "live", "Live camera"
        IMAGE = "image", "Image upload"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="detection_sessions")
    source = models.CharField(max_length=10, choices=Source.choices)
    location = models.CharField(max_length=120, default="Unspecified")
    engine = models.CharField(max_length=16, blank=True, help_text="Engine that handled the most recent frame.")
    started_at = models.DateTimeField(default=timezone.now, db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    frames_processed = models.PositiveIntegerField(default=0)
    faces_detected = models.PositiveIntegerField(default=0)
    fallback_frames = models.PositiveIntegerField(default=0)
    avg_latency_ms = models.FloatField(default=0.0)
    avg_fps = models.FloatField(default=0.0, help_text="Measured end-to-end by the browser.")

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"{self.get_source_display()} #{self.pk} @ {self.location}"

    @property
    def is_open(self) -> bool:
        return self.ended_at is None


class DetectionRecord(models.Model):
    """A persisted analysis: an uploaded image, or a sampled live frame."""

    session = models.ForeignKey(DetectionSession, on_delete=models.CASCADE, related_name="records")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    source_name = models.CharField(max_length=255, blank=True)
    engine = models.CharField(max_length=16)
    face_count = models.PositiveSmallIntegerField(default=0)
    masked_count = models.PositiveSmallIntegerField(default=0)
    unmasked_count = models.PositiveSmallIntegerField(default=0)
    latency_ms = models.FloatField(default=0.0)
    image = models.FileField(upload_to="records/%Y/%m/%d/", blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["unmasked_count", "created_at"])]

    def __str__(self):
        return f"Record #{self.pk} ({self.face_count} faces)"


class DetectedFace(models.Model):
    record = models.ForeignKey(DetectionRecord, on_delete=models.CASCADE, related_name="faces")
    label = models.CharField(max_length=16, db_index=True)  # with_mask | without_mask
    confidence = models.FloatField()
    x = models.PositiveIntegerField()
    y = models.PositiveIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.label} {self.confidence:.2f}"
