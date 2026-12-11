from django import forms


class HistoryFilterForm(forms.Form):
    STATUS = [("", "All results"), ("violations", "Contains unmasked faces"), ("compliant", "All faces masked")]
    ENGINES = [("", "Any engine"), ("local", "Local MobileNetV2"), ("external", "External API")]

    status = forms.ChoiceField(choices=STATUS, required=False)
    engine = forms.ChoiceField(choices=ENGINES, required=False)
    source = forms.ChoiceField(choices=[("", "Any source"), ("live", "Live camera"), ("image", "Image upload")], required=False)
    date_from = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    date_to = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    q = forms.CharField(required=False, max_length=80, label="Location or file name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "input")
