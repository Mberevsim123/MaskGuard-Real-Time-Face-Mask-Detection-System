from django.urls import path

from . import views

app_name = "modelops"

urlpatterns = [path("", views.overview, name="overview")]
