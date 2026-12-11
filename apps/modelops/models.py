from django.conf import settings
from django.db import models
from django.utils import timezone


class TrainingRun(models.Model):
    class Status(models.TextChoices):
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    started_at = models.DateTimeField(default=timezone.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RUNNING)
    # hyper-parameters named in the document (learning rate, epochs, batch size)
    learning_rate = models.FloatField()
    epochs_requested = models.PositiveSmallIntegerField()
    epochs_completed = models.PositiveSmallIntegerField(default=0)
    batch_size = models.PositiveSmallIntegerField()
    unfrozen_layers = models.PositiveSmallIntegerField(default=20)
    input_size = models.PositiveSmallIntegerField(default=224)
    seed = models.PositiveIntegerField(default=42)
    # dataset split (document Table 3.1)
    train_samples = models.PositiveIntegerField(default=0)
    val_samples = models.PositiveIntegerField(default=0)
    test_samples = models.PositiveIntegerField(default=0)
    class_counts = models.JSONField(default=dict, blank=True)
    history = models.JSONField(default=dict, blank=True)
    model_path = models.CharField(max_length=500, blank=True)
    model_size_mb = models.FloatField(null=True, blank=True)
    error = models.TextField(blank=True)

    class Meta:
        ordering = ["-started_at"]

    def __str__(self):
        return f"Training run #{self.pk} ({self.status})"


class ModelEvaluation(models.Model):
    class Mode(models.TextChoices):
        CLASSIFIER = "classifier", "Classifier only (face crops)"
        PIPELINE = "pipeline", "Full pipeline (detect + classify)"

    engine = models.CharField(max_length=16)  # local | external
    mode = models.CharField(max_length=12, choices=Mode.choices)
    evaluated_at = models.DateTimeField(default=timezone.now, db_index=True)
    training_run = models.ForeignKey(TrainingRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="evaluations")
    samples = models.PositiveIntegerField()
    unprocessed = models.PositiveIntegerField(default=0, help_text="Images where no face was found or the file was unreadable.")
    accuracy = models.FloatField()
    precision = models.FloatField()
    recall = models.FloatField()
    f1 = models.FloatField()
    confusion = models.JSONField(default=list)  # [[TP_mask, FN],[FP, TN]] by CLASS_ORDER, rows = truth
    per_class = models.JSONField(default=dict)
    mean_latency_ms = models.FloatField(default=0.0)
    fps = models.FloatField(default=0.0)
    model_size_mb = models.FloatField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["-evaluated_at"]

    def __str__(self):
        return f"{self.engine} {self.mode} acc={self.accuracy:.3f}"

    @property
    def meets_accuracy(self) -> bool:
        return self.accuracy >= settings.MASKGUARD["REQUIRED_ACCURACY"]
