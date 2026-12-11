from django.urls import path

from . import views

app_name = "engines"

urlpatterns = [
    path("", views.engine_settings, name="settings"),
    path("test/<str:kind>/", views.test_engine, name="test"),
]
