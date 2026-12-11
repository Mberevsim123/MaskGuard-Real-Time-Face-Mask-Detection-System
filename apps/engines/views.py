from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.core.permissions import admin_required

from . import services
from .forms import ExternalConfigForm, LocalConfigForm, SelectionForm
from .models import EngineSelection, ExternalEngineConfig, LocalEngineConfig

FORMS = {
    "selection": (SelectionForm, EngineSelection, "sel"),
    "local": (LocalConfigForm, LocalEngineConfig, "loc"),
    "external": (ExternalConfigForm, ExternalEngineConfig, "ext"),
}


@admin_required
def engine_settings(request):
    bound = request.POST.get("form") if request.method == "POST" else None
    forms = {}
    for name, (form_cls, model, prefix) in FORMS.items():
        instance = model.load()
        if bound == name:
            forms[name] = form_cls(request.POST, instance=instance, prefix=prefix)
        else:
            forms[name] = form_cls(instance=instance, prefix=prefix)

    if bound in FORMS:
        form = forms[bound]
        if form.is_valid():
            form.save()
            messages.success(request, "Engine settings saved.")
            return redirect("engines:settings")
        messages.error(request, "Some settings are invalid. Fix the highlighted fields and save again.")

    return render(request, "engines/settings.html", {"forms": forms, "status": services.status(), "open_section": bound})


@admin_required
@require_POST
def test_engine(request, kind):
    if kind not in ("local", "external"):
        raise Http404
    return JsonResponse(services.test_engine(kind))
