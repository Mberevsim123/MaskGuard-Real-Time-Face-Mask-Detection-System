from django.contrib import admin
from django.urls import include, path
from django.http import HttpResponse

from apps.core.views import protected_media

urlpatterns = [
    path("health/", lambda request: HttpResponse("ok"), name="health"),
    path("admin/", admin.site.urls),
    path("accounts/", include("apps.accounts.urls")),
    path("detection/", include("apps.detection.urls")),
    path("alerts/", include("apps.alerts.urls")),
    path("engines/", include("apps.engines.urls")),
    path("models/", include("apps.modelops.urls")),
    path("media/<path:path>", protected_media, name="media"),
    path("", include("apps.dashboard.urls")),
]

handler403 = "apps.core.views.permission_denied"
