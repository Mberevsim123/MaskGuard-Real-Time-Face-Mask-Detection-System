from django.apps import AppConfig


class EnginesConfig(AppConfig):
    name = "apps.engines"
    label = "engines"

    def ready(self):
        from . import signals  # noqa: F401  (invalidates the config cache on save)
