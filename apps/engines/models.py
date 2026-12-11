from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.core.models import SingletonModel

from .external_engine import DEFAULT_LABEL_MAP

VALID_LABELS = {"with_mask", "without_mask"}


def default_model_path() -> str:
    return settings.MASKGUARD["DEFAULT_MODEL_PATH"]


def default_label_map() -> dict:
    return dict(DEFAULT_LABEL_MAP)


class EngineSelection(SingletonModel):
    class Kind(models.TextChoices):
        LOCAL = "local", "Local MobileNetV2 (CPU)"
        EXTERNAL = "external", "External API"

    active_engine = models.CharField(max_length=16, choices=Kind.choices, default=Kind.LOCAL)
    fallback_enabled = models.BooleanField(
        default=True, help_text="If the active engine fails, automatically try the other one."
    )
    confidence_threshold = models.FloatField(
        default=0.5,
        validators=[MinValueValidator(0.0), MaxValueValidator(1.0)],
        help_text="Faces classified below this confidence are discarded (0 to 1).",
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Active engine: {self.get_active_engine_display()}"


class LocalEngineConfig(SingletonModel):
    class Detector(models.TextChoices):
        MTCNN = "mtcnn", "MTCNN (document default)"
        OPENCV = "opencv", "OpenCV Haar cascade (faster, less accurate)"

    model_path = models.CharField(max_length=500, default=default_model_path)
    face_detector = models.CharField(max_length=16, choices=Detector.choices, default=Detector.MTCNN)
    input_size = models.PositiveSmallIntegerField(default=224, help_text="MobileNetV2 input size in pixels.")
    min_face_px = models.PositiveSmallIntegerField(default=20, help_text="Ignore faces smaller than this many pixels.")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "Local engine configuration"


class ExternalEngineConfig(SingletonModel):
    class AuthMode(models.TextChoices):
        QUERY = "query", "API key as query parameter"
        HEADER = "header", "API key in a custom header"
        BEARER = "bearer", "Bearer token"
        NONE = "none", "No authentication"

    class RequestMode(models.TextChoices):
        BASE64_BODY = "base64_body", "Base64 image as request body (Roboflow style)"
        MULTIPART = "multipart", "Multipart file upload"
        JSON_BASE64 = "json_base64", "JSON body with base64 image"

    class BoxFormat(models.TextChoices):
        CENTER = "xywh_center", "Centre x, centre y, width, height"
        TOPLEFT = "xywh_topleft", "Left, top, width, height"
        XYXY = "xyxy", "Left, top, right, bottom"

    endpoint_url = models.URLField(max_length=500, blank=True, help_text="Full URL of the detection endpoint.")
    auth_mode = models.CharField(max_length=10, choices=AuthMode.choices, default=AuthMode.QUERY)
    auth_name = models.CharField(max_length=60, default="api_key", help_text="Query parameter or header name carrying the key.")
    api_key_env = models.CharField(
        max_length=60, default="EXTERNAL_API_KEY",
        help_text="Name of the environment variable that holds the key. The key itself is never stored in the database.",
    )
    request_mode = models.CharField(max_length=16, choices=RequestMode.choices, default=RequestMode.BASE64_BODY)
    file_field = models.CharField(max_length=40, default="file", help_text="Form or JSON field name for the image.")
    timeout_seconds = models.FloatField(default=10.0, validators=[MinValueValidator(1.0), MaxValueValidator(60.0)])
    predictions_path = models.CharField(max_length=120, default="predictions", help_text="Dotted path to the list of detections in the response.")
    label_key = models.CharField(max_length=60, default="class")
    confidence_key = models.CharField(max_length=60, default="confidence")
    bbox_format = models.CharField(max_length=16, choices=BoxFormat.choices, default=BoxFormat.CENTER)
    bbox_keys = models.CharField(max_length=120, default="x,y,width,height", help_text="Four comma-separated field names, in the order of the box format.")
    bbox_container = models.CharField(max_length=60, blank=True, help_text="Only if the box is nested under one key (as a dict or a 4-item list).")
    bbox_normalized = models.BooleanField(default=False, help_text="Box values are fractions (0 to 1) of the image size.")
    label_map = models.JSONField(default=default_label_map, help_text='Maps the API\'s class names to "with_mask" or "without_mask". Other classes are ignored.')
    extra_params = models.JSONField(default=dict, blank=True, help_text="Extra query parameters sent with every request.")
    verify_ssl = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "External API configuration"

    def clean(self):
        errors = {}
        keys = [k.strip() for k in self.bbox_keys.split(",") if k.strip()]
        if len(keys) != 4 and not self.bbox_container:
            errors["bbox_keys"] = "Provide exactly four comma-separated field names."
        if not isinstance(self.label_map, dict) or not self.label_map:
            errors["label_map"] = "Provide a JSON object such as {\"mask\": \"with_mask\", \"no_mask\": \"without_mask\"}."
        elif not set(self.label_map.values()) <= VALID_LABELS:
            errors["label_map"] = "Values must be \"with_mask\" or \"without_mask\"."
        if not isinstance(self.extra_params, dict) or not all(isinstance(v, (str, int, float)) for v in self.extra_params.values()):
            errors["extra_params"] = "Provide a JSON object of simple values."
        if self.endpoint_url and not self.endpoint_url.lower().startswith(("http://", "https://")):
            errors["endpoint_url"] = "Use an http:// or https:// URL."
        if errors:
            raise ValidationError(errors)
