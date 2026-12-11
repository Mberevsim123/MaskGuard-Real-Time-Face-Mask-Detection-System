from django.apps import AppConfig


class AlertsConfig(AppConfig):
    name = "apps.alerts"
    label = "alerts"

    def ready(self):
        from . import receivers  # noqa: F401  (subscribes to the detection event)
