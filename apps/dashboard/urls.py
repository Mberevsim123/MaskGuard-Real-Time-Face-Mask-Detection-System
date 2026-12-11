from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.index, name="index"),
    path("api/dashboard/summary/", views.api_summary, name="api_summary"),
]
