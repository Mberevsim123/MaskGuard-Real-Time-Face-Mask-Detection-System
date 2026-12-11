from django import forms

from .models import EngineSelection, ExternalEngineConfig, LocalEngineConfig


class _Styled(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            w = field.widget
            if isinstance(w, forms.CheckboxInput):
                w.attrs.setdefault("class", "check")
            elif isinstance(w, forms.RadioSelect):
                pass
            else:
                w.attrs.setdefault("class", "input")


class SelectionForm(_Styled):
    class Meta:
        model = EngineSelection
        fields = ("active_engine", "fallback_enabled", "confidence_threshold")
        widgets = {"active_engine": forms.RadioSelect}


class LocalConfigForm(_Styled):
    class Meta:
        model = LocalEngineConfig
        fields = ("model_path", "face_detector", "input_size", "min_face_px")


class ExternalConfigForm(_Styled):
    class Meta:
        model = ExternalEngineConfig
        fields = (
            "endpoint_url", "auth_mode", "auth_name", "api_key_env", "request_mode", "file_field",
            "timeout_seconds", "predictions_path", "label_key", "confidence_key", "bbox_format",
            "bbox_keys", "bbox_container", "bbox_normalized", "label_map", "extra_params", "verify_ssl",
        )
        widgets = {
            "label_map": forms.Textarea(attrs={"rows": 7, "spellcheck": "false"}),
            "extra_params": forms.Textarea(attrs={"rows": 3, "spellcheck": "false"}),
        }
