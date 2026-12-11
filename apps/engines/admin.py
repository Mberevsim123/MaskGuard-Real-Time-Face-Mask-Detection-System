from django.contrib import admin

from .models import EngineSelection, ExternalEngineConfig, LocalEngineConfig

admin.site.register(EngineSelection)
admin.site.register(LocalEngineConfig)
admin.site.register(ExternalEngineConfig)
