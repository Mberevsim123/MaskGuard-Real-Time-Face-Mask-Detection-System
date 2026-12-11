from django.urls import path

from . import views

app_name = "alerts"

urlpatterns = [
    path("", views.alert_list, name="list"),
    path("api/summary/", views.api_summary, name="api_summary"),
    path("<int:pk>/", views.alert_detail, name="detail"),
    path("<int:pk>/transition/", views.alert_transition, name="transition"),
]
