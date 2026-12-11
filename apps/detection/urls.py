from django.urls import path

from . import views

app_name = "detection"

urlpatterns = [
    path("live/", views.live_monitor, name="live"),
    path("analyze/", views.analyze_images, name="analyze"),
    path("history/", views.history, name="history"),
    path("history/export.csv", views.export_csv, name="export_csv"),
    path("history/<int:pk>/", views.record_detail, name="record_detail"),
    path("history/<int:pk>/delete/", views.record_delete, name="record_delete"),
    path("api/session/start/", views.api_session_start, name="api_session_start"),
    path("api/session/<int:pk>/end/", views.api_session_end, name="api_session_end"),
    path("api/frame/", views.api_frame, name="api_frame"),
]
